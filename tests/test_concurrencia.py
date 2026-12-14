"""Envíos simultáneos: el mismo archivo no debe procesarse ni guardarse dos veces."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from app.extractor import ExtractorFalso, Resultado
from app.service import Procesador
from tests.conftest import PDF


class ExtractorLento:
    """Tarda lo suficiente para que los envíos se pisen, y cuenta cuántas veces lo llaman."""

    def __init__(self, demora: float = 0.3, **cambios) -> None:
        self.demora = demora
        self.cambios = cambios
        self.llamadas = 0
        self._candado = threading.Lock()

    def extraer(self, contenido: bytes, tipo: str) -> Resultado:
        with self._candado:
            self.llamadas += 1
        time.sleep(self.demora)
        datos = ExtractorFalso().extraer(contenido, tipo).datos | self.cambios
        return Resultado(datos=datos, modelo="prueba")


def en_paralelo(tareas):
    with ThreadPoolExecutor(max_workers=len(tareas)) as piscina:
        return [f.result() for f in [piscina.submit(t) for t in tareas]]


def test_el_mismo_archivo_enviado_a_la_vez_se_procesa_una_sola_vez(repositorio) -> None:
    extractor = ExtractorLento()
    procesador = Procesador(extractor, repositorio)
    resultados = en_paralelo([lambda: procesador.procesar(PDF, "a.pdf")] * 6)
    assert extractor.llamadas == 1
    assert sorted(existia for _, existia in resultados) == [False] + [True] * 5
    assert len({extraccion.id for extraccion, _ in resultados}) == 1
    assert repositorio.listar()[1] == 1


def test_archivos_distintos_no_se_esperan_entre_si(repositorio) -> None:
    extractor = ExtractorLento(demora=0.4)
    procesador = Procesador(extractor, repositorio)
    inicio = time.monotonic()
    en_paralelo([lambda i=i: procesador.procesar(PDF + bytes([i]), "x.pdf") for i in range(4)])
    assert time.monotonic() - inicio < 1.2  # en fila serían 1.6 s
    assert extractor.llamadas == 4


def test_dos_archivos_con_el_mismo_folio_enviados_a_la_vez_se_marcan(repositorio) -> None:
    procesador = Procesador(ExtractorLento(), repositorio)
    resultados = en_paralelo(
        [
            lambda: procesador.procesar(PDF + b"1", "a.pdf"),
            lambda: procesador.procesar(PDF + b"2", "b.pdf"),
        ]
    )
    estados = sorted(extraccion.estado for extraccion, _ in resultados)
    assert estados == ["ok", "revisar"]
    marcada = next(e for e, _ in resultados if e.estado == "revisar")
    assert marcada.hallazgos[0].codigo == "FOLIO_DUPLICADO"


def test_dos_procesos_con_la_misma_base_no_crean_dos_registros(repositorio) -> None:
    """Dos `Procesador` distintos no comparten candados: solo el índice único los frena."""
    uno = Procesador(ExtractorLento(), repositorio)
    otro = Procesador(ExtractorLento(), repositorio)
    resultados = en_paralelo(
        [lambda: uno.procesar(PDF, "a.pdf"), lambda: otro.procesar(PDF, "a.pdf")]
    )
    assert repositorio.listar()[1] == 1
    assert len({extraccion.id for extraccion, _ in resultados}) == 1
    assert sorted(existia for _, existia in resultados) == [False, True]


def test_el_candado_se_descarta_al_terminar(repositorio) -> None:
    procesador = Procesador(ExtractorFalso(), repositorio)
    procesador.procesar(PDF, "a.pdf")
    assert procesador._candados == {}
