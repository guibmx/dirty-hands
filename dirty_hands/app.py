import argparse
import logging
import logging.handlers
import sys
from dataclasses import replace
from pathlib import Path

from . import windows
from .camera import CameraThread, list_cameras
from .camera_test import find_fastest_mode
from .interface import Panel
from .output import OutputThread
from .settings import data_directory, load_settings, save_settings
from .vision import VisionThread

SHUTDOWN_SECONDS = 2.0


def main(arguments: list[str] | None = None) -> int:
    options = _parse(arguments)
    _configure_logging()
    if options.listar_cameras:
        _print_cameras()
        return 0
    instance = windows.acquire_single_instance()
    if instance is None:
        print("O Dirty Hands já está aberto.")
        return 1
    windows.enable_dpi_awareness()
    windows.request_precise_timers()
    settings = load_settings()
    if options.camera:
        settings = replace(settings, camera_name=options.camera)
        save_settings(settings)
    if options.testar_camera:
        return _test_camera(settings)
    _run(settings, options.gravar)
    return 0


def _run(settings, recording_path: Path | None) -> None:
    desktop = windows.WindowsDesktop()
    output = OutputThread(desktop)
    camera = CameraThread(settings)
    vision = VisionThread(settings, camera, output, recording_path)
    panel = Panel(desktop, camera, vision, output)
    workers = (output, camera, vision)
    for worker in workers:
        worker.start()
    try:
        panel.run()
    except KeyboardInterrupt:
        pass
    finally:
        for worker in (vision, output, camera):
            worker.stop()
        for worker in (vision, output, camera):
            worker.join(SHUTDOWN_SECONDS)


def _test_camera(settings) -> int:
    print("Testando os modos da câmera. Leva cerca de um minuto; deixe a luz como no uso normal.\n")
    best = find_fastest_mode(settings, report=print)
    if best is None:
        print("\nA câmera não abriu em nenhum modo. Feche outros programas que usem a câmera.")
        return 1
    save_settings(best.apply_to(settings))
    print(f"\nModo escolhido e salvo: {best}")
    return 0


def _print_cameras() -> None:
    names = dict.fromkeys(device.name for device in list_cameras())
    print("\n".join(names) or "Nenhuma câmera encontrada")


def _parse(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="dirty_hands", description="Controle do PC por gestos de mão"
    )
    parser.add_argument("--camera", metavar="NOME", help="parte do nome da câmera a usar")
    parser.add_argument("--listar-cameras", action="store_true", help="mostra as câmeras")
    parser.add_argument(
        "--testar-camera", action="store_true", help="mede os modos da câmera e salva o melhor"
    )
    parser.add_argument(
        "--gravar",
        type=Path,
        metavar="ARQUIVO",
        help="salva só os pontos da mão, sem imagem, para ajuste fino",
    )
    return parser.parse_args(arguments)


def _configure_logging() -> None:
    directory = data_directory()
    directory.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(threadName)s %(message)s",
        handlers=[
            logging.handlers.RotatingFileHandler(
                directory / "dirty-hands.log", maxBytes=500_000, backupCount=2, encoding="utf-8"
            ),
            logging.StreamHandler(sys.stderr),
        ],
    )
