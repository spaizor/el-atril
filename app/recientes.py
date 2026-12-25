"""Lista de las ultimas carpetas abiertas, guardada en %APPDATA%\\El Atril\\recientes.json.

Se guarda fuera del programa para que valga igual como script y como .exe, y para que la
lista de cada usuario no acabe dentro del proyecto.
"""
import json
import os
import threading
import time

MAXIMO = 10
FICHERO = os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'),
                       'El Atril', 'recientes.json')

# Puede haber varias ventanas de El Atril abiertas, cada una en su proceso. Si dos tocan el
# mismo fichero en el mismo instante, Windows le niega el acceso a una: se reintenta un momento.
INTENTOS, ESPERA = 25, 0.02


def leer_json(fichero):
    """Lo que hay guardado en el fichero, o None si no existe o no se entiende. Lo usa tambien
    memoria.py."""
    for _ in range(INTENTOS):
        try:
            with open(fichero, encoding='utf-8') as f:
                return json.load(f)
        except PermissionError:
            time.sleep(ESPERA)
        except (OSError, ValueError):
            break
    return None


def guardar_json(fichero, datos):
    """Guarda el fichero de golpe: lo escribe en uno temporal y lo cambia por el bueno. Asi otra
    ventana nunca lo lee a medias ni vacio (lo daria por perdido y guardaria encima), y un corte
    a mitad no lo estropea. Si no se puede guardar, el programa sigue sin recordar."""
    temporal = f'{fichero}.{os.getpid()}-{threading.get_ident()}.tmp'
    try:
        os.makedirs(os.path.dirname(fichero), exist_ok=True)
        with open(temporal, 'w', encoding='utf-8') as f:
            json.dump(datos, f, ensure_ascii=False, indent=1)
        for _ in range(INTENTOS):
            try:
                os.replace(temporal, fichero)
                return
            except PermissionError:
                time.sleep(ESPERA)
    except OSError:
        pass
    try:
        os.remove(temporal)
    except OSError:
        pass


def clave(ruta):
    """Para comparar rutas sin que importen mayusculas ni barras."""
    return os.path.normcase(os.path.abspath(ruta))


def _leer():
    datos = leer_json(FICHERO)
    return [r for r in datos if isinstance(r, str)] if isinstance(datos, list) else []


def _guardar(rutas):
    guardar_json(FICHERO, rutas)


def listar():
    """[{nombre, ruta, existe}] de la mas reciente a la mas antigua."""
    return [{'nombre': os.path.basename(r.rstrip('\\/')) or r, 'ruta': r,
             'existe': os.path.isdir(r)} for r in _leer()]


def anotar(ruta):
    """Pone la carpeta la primera de la lista."""
    ruta = os.path.abspath(ruta)
    rutas = [r for r in _leer() if clave(r) != clave(ruta)]
    _guardar([ruta] + rutas[:MAXIMO - 1])


def quitar(ruta):
    _guardar([r for r in _leer() if clave(r) != clave(ruta)])
