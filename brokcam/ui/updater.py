"""Interface da atualização automática: procura ao abrir, avisa, baixa, confere e instala.

A lógica (GitHub, versões, SHA-256, linha de comando do instalador) fica em
:mod:`brokcam.update`; aqui ficam só a thread, os diálogos e o fechamento do programa.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox, QProgressDialog, QPushButton, QTextBrowser,
    QVBoxLayout, QWidget,
)

from brokcam import __version__
from brokcam import update as up

from .icons import app_pixmap

log = logging.getLogger("brokcam.ui.updater")

KIND_TEXT = {
    "installer": "O BrokCAM vai baixar o instalador, conferir a assinatura SHA-256, fechar, atualizar e "
                 "abrir de novo sozinho. Suas preferências, ferramentas e projetos são mantidos.",
    "portable": "Esta é a versão portátil: baixe o pacote novo na página da versão e substitua a pasta "
                "(suas preferências ficam em %APPDATA%\\BrokCAM e são mantidas).",
    "source": "Você está rodando o BrokCAM pelo código-fonte: atualize com git pull (ou baixe o pacote "
              "na página da versão).",
}


class UpdateDialog(QDialog):
    """Mostra a versão nova e as notas; ``choice`` = "install" | "page" | "later" | "skip"."""

    def __init__(self, rel: up.ReleaseInfo, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.choice = "later"
        self.setWindowTitle("Atualização do BrokCAM")
        self.setMinimumSize(560, 460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 14)
        lay.setSpacing(10)
        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_pixmap(48, self.devicePixelRatioF()))
        head.addWidget(logo)
        col = QVBoxLayout()
        t = QLabel(f"BrokCAM {rel.version} está disponível")
        t.setObjectName("Heading")
        t.setStyleSheet("font-size: 15pt;")
        beta = " (versão de teste)" if rel.prerelease else ""
        v = QLabel(f"Você usa a versão {__version__}. Novidades da {rel.version}{beta}:")
        v.setObjectName("Muted")
        col.addWidget(t)
        col.addWidget(v)
        head.addLayout(col, 1)
        lay.addLayout(head)
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(up.changes_text(rel.notes) or "Sem notas para esta versão.")
        notes.setAccessibleName(f"Novidades da versão {rel.version}")
        lay.addWidget(notes, 1)
        info = QLabel(KIND_TEXT.get(kind, ""))
        info.setWordWrap(True)
        info.setObjectName("Muted")
        lay.addWidget(info)

        bb = QDialogButtonBox()
        can_install = kind == "installer" and up.pick_asset(rel, kind) is not None
        main = QPushButton("Atualizar agora" if can_install else "Abrir página da versão")
        main.setDefault(True)
        main.setProperty("primary", True)
        bb.addButton(main, QDialogButtonBox.ButtonRole.AcceptRole)
        later = bb.addButton("Lembrar depois", QDialogButtonBox.ButtonRole.RejectRole)
        skip = bb.addButton("Pular esta versão", QDialogButtonBox.ButtonRole.DestructiveRole)
        skip.setToolTip("Não avisar mais sobre esta versão ao abrir (Ajuda › Procurar atualizações continua "
                        "mostrando).")
        main.clicked.connect(lambda: self._done("install" if can_install else "page"))
        later.clicked.connect(lambda: self._done("later"))
        skip.clicked.connect(lambda: self._done("skip"))
        lay.addWidget(bb)

    def _done(self, choice: str) -> None:
        self.choice = choice
        self.accept() if choice in ("install", "page") else self.reject()


class Updater(QObject):
    """Procura, baixa e instala atualizações para a janela principal ``win``."""

    _found = Signal(object, bool)        # ReleaseInfo | None, manual
    _failed = Signal(str, bool)          # mensagem, manual
    _progress = Signal(float, str)
    _downloaded = Signal(object, object)  # Path | None, erro | None

    def __init__(self, win: Any) -> None:
        super().__init__(win)
        self.win = win
        self.busy = False
        self.pending_cmd: list[str] | None = None
        self._cancel = False
        self._dlg: QProgressDialog | None = None
        self._release: up.ReleaseInfo | None = None
        self._found.connect(self._on_found)
        self._failed.connect(self._on_failed)
        self._progress.connect(self._on_progress)
        self._downloaded.connect(self._on_downloaded)

    def _values(self) -> dict[str, Any]:
        return self.win.settings.group_values(up.UPDATE_GROUP)

    # ------------------------------------------------------------------ procurar
    def check_on_start(self) -> None:
        if os.environ.get("BROKCAM_NO_UPDATE_CHECK"):
            return
        if bool(self._values()["check_on_start"]):
            self.check(manual=False)

    def check(self, manual: bool = True) -> None:
        if self.busy:
            return
        self.busy = True
        # quem já usa uma beta continua recebendo as betas seguintes
        pre = bool(self._values()["prerelease"]) or up.is_prerelease(__version__)
        if manual:
            self.win.statusBar().showMessage("Procurando atualizações…", 3000)

        def work() -> None:
            try:
                rel = up.check_for_update(__version__, pre)
            except Exception as exc:  # noqa: BLE001 — sem internet, GitHub fora do ar etc.
                self._failed.emit(str(exc), manual)
                return
            self._found.emit(rel, manual)

        threading.Thread(target=work, name="brokcam-update-check", daemon=True).start()

    def _on_failed(self, msg: str, manual: bool) -> None:
        self.busy = False
        log.info("Não foi possível procurar atualizações: %s", msg)
        if manual:
            QMessageBox.warning(self.win, "Procurar atualizações",
                                f"Não foi possível consultar as versões no GitHub.\n\n{msg}\n\n"
                                f"Confira a internet ou veja em {up.RELEASES_PAGE}")

    def _on_found(self, rel: up.ReleaseInfo | None, manual: bool) -> None:
        self.busy = False
        if rel is None:
            log.info("BrokCAM %s está atualizado.", __version__)
            if manual:
                QMessageBox.information(self.win, "Procurar atualizações",
                                        f"Você já tem a versão mais recente do BrokCAM ({__version__}).")
            return
        log.info("Nova versão disponível: %s (atual %s)", rel.version, __version__)
        if not manual and self.win.settings.get("update_skip") == rel.version:
            self.win.statusBar().showMessage(
                f"BrokCAM {rel.version} disponível (pulada) — Ajuda › Procurar atualizações.", 8000)
            return
        kind = up.install_kind()
        dlg = UpdateDialog(rel, kind, self.win)
        dlg.exec()
        choice = dlg.choice
        dlg.deleteLater()
        if choice == "skip":
            self.win.settings.set("update_skip", rel.version)
            self.win.settings.save()
        elif choice == "later":
            self.win.statusBar().showMessage(
                f"BrokCAM {rel.version} disponível — Ajuda › Procurar atualizações para instalar.", 8000)
        elif choice == "page":
            QDesktopServices.openUrl(QUrl(rel.page))
        elif choice == "install":
            self.install(rel)

    # ------------------------------------------------------------------ instalar
    def install(self, rel: up.ReleaseInfo) -> None:
        if getattr(self.win.machine, "streaming", False):
            QMessageBox.information(self.win, "Atualizar o BrokCAM",
                                    "Um programa está sendo enviado à máquina. Atualize depois que o envio "
                                    "terminar (Ajuda › Procurar atualizações).")
            return
        asset = up.pick_asset(rel, "installer")
        sums = rel.asset("SHA256SUMS.txt")
        if asset is None or sums is None:
            QMessageBox.warning(self.win, "Atualizar o BrokCAM",
                                "Esta versão não tem instalador ou somas de verificação publicadas. "
                                "Abrindo a página da versão.")
            QDesktopServices.openUrl(QUrl(rel.page))
            return
        self._release = rel
        self._cancel = False
        dest = Path(tempfile.gettempdir()) / "BrokCAM-atualizacao" / asset.name
        dlg = QProgressDialog(f"Baixando o BrokCAM {rel.version}…", "Cancelar", 0, 1000, self.win)
        dlg.setWindowTitle("Atualizar o BrokCAM")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.canceled.connect(self._on_cancel)
        dlg.show()
        self._dlg = dlg
        self.busy = True

        def work() -> None:
            try:
                sums_text = up._get(sums.url, 20.0).decode("utf-8", "replace")
                path = up.download(asset.url, dest, lambda f, m: self._progress.emit(f, m), lambda: self._cancel)
                self._progress.emit(1.0, "Conferindo a assinatura SHA-256…")
                if not up.verify_sha256(path, sums_text, asset.name):
                    try:
                        path.unlink()
                    except OSError:
                        pass
                    raise ValueError("A soma SHA-256 do instalador baixado não confere com a publicada. "
                                     "O arquivo foi descartado por segurança.")
                self._downloaded.emit(path, None)
            except Exception as exc:  # noqa: BLE001
                self._downloaded.emit(None, exc)

        threading.Thread(target=work, name="brokcam-update-download", daemon=True).start()

    def _on_cancel(self) -> None:
        self._cancel = True

    def _on_progress(self, frac: float, msg: str) -> None:
        if self._dlg is not None:
            self._dlg.setValue(int(max(0.0, min(1.0, frac)) * 1000))
            self._dlg.setLabelText(msg)

    def _on_downloaded(self, path: Path | None, err: Exception | None) -> None:
        self.busy = False
        if self._dlg is not None:
            self._dlg.close()
            self._dlg.deleteLater()
            self._dlg = None
        rel = self._release
        if err is not None or path is None or rel is None:
            if isinstance(err, InterruptedError):
                self.win.statusBar().showMessage("Atualização cancelada.", 4000)
                return
            log.warning("Falha ao baixar a atualização: %s", err)
            QMessageBox.warning(self.win, "Atualizar o BrokCAM",
                                f"Não foi possível baixar a atualização:\n\n{err}")
            return
        log.info("Instalador %s baixado e conferido (SHA-256 ok): %s", rel.version, path)
        logf = Path(tempfile.gettempdir()) / "BrokCAM-atualizacao" / "instalador.log"
        self.pending_cmd = up.installer_command(path, logf)
        self.win.statusBar().showMessage(f"Instalando o BrokCAM {rel.version}: o programa vai fechar e abrir de novo.")
        if not self.win.close():
            # o usuário cancelou (ex.: não quis fechar o projeto): instala na próxima vez que fechar
            self.win.statusBar().showMessage(
                f"BrokCAM {rel.version} baixado: será instalado quando você fechar o programa.", 10000)

    def launch_pending(self) -> None:
        """Chamado no fechamento da janela: roda o instalador baixado, se houver."""
        cmd, self.pending_cmd = self.pending_cmd, None
        if not cmd:
            return
        try:
            flags = 0
            if sys.platform == "win32":
                flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
            subprocess.Popen(cmd, close_fds=True, creationflags=flags)  # noqa: S603
            log.info("Instalador iniciado: %s", " ".join(cmd))
        except OSError as exc:
            log.error("Não foi possível iniciar o instalador: %s", exc)
