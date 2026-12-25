"""Lectura de una carpeta de documentos: lista las hojas (.md), las convierte a HTML y busca en ellas.

No depende de la ventana (pywebview): todo es Python puro y se puede probar por separado.
Las rutas que se intercambian con la pagina son relativas a la carpeta y con '/' como separador.
"""
import base64
import codecs
import html
import os
import re
import unicodedata
from collections import deque
from urllib.parse import unquote

import mistune
from mistune.util import safe_entity
from pygments import highlight
from pygments.formatters.html import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

# Carpetas que no se recorren nunca: ocultas (empiezan por '.') y las de herramientas que
# solo tienen documentacion de terceros (paquetes, entornos virtuales...).
CARPETAS_IGNORADAS = {'node_modules', '__pycache__', 'venv', 'site-packages'}

# Las hojas de Markdown. La pagina tiene la misma lista en ES_HOJA (app.js).
EXTENSIONES_HOJA = ('.md', '.markdown', '.mdown')

# Hoja que se abre al cargar la carpeta, por orden de preferencia (sin distinguir mayusculas y
# con cualquiera de esas extensiones).
HOJAS_INICIO = ('readme', 'leeme', 'léeme', '0_leeme', 'index')

EXTENSIONES_EXCEL = ('.xlsx', '.xlsm', '.xls')

# Lo unico que se abre desde un enlace: documentos que su programa ensena, no ejecuta. Es una
# lista de permitidos y no de prohibidos porque a una de prohibidos siempre le falta algo. El
# resto (programas, scripts, accesos directos, ficheros sin extension...) sale en gris. No
# anadir nada que Windows pueda ejecutar al abrirlo (.py, .js, .jar, .lnk, .chm, .iso...).
EXTENSIONES_PERMITIDAS = {
    *EXTENSIONES_EXCEL,   # el panel tambien los abre por aqui
    # Documentos
    '.pdf', '.epub', '.djvu', '.rtf', '.doc', '.docx', '.ppt', '.pptx', '.odt', '.ods', '.odp',
    '.html', '.htm',
    # Texto y datos
    '.txt', '.log', '.csv', '.tsv', '.json', '.xml', '.yaml', '.yml', '.toml', '.ini', '.cfg',
    '.conf', '.rst', '.tex', '.diff', '.patch',
    # Codigo que Windows abre en un editor
    '.c', '.h', '.cpp', '.hpp', '.cs', '.java', '.kt', '.go', '.rs', '.ts', '.css', '.sql',
    # Imagenes, audio y video
    '.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp', '.ico', '.avif', '.tif', '.tiff',
    '.heic', '.mp3', '.wav', '.ogg', '.flac', '.m4a', '.mp4', '.m4v', '.mkv', '.webm', '.avi',
    '.mov',
    # Comprimidos
    '.zip', '.7z', '.rar', '.tar', '.gz',
}

# Imagenes que se ensenan dentro de las hojas. La pagina se carga como texto, sin ruta base,
# asi que cada imagen de la carpeta va metida en el HTML (data: URI en base64).
TIPOS_IMAGEN = {
    '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif',
    '.webp': 'image/webp', '.svg': 'image/svg+xml', '.bmp': 'image/bmp', '.ico': 'image/x-icon',
    '.avif': 'image/avif',
}
MAX_IMAGEN = 15 * 1024 * 1024        # una imagen mas grande no se mete (sale el aviso)
MAX_IMAGENES_HOJA = 60 * 1024 * 1024  # entre todas las de una hoja, para que no se atasque

_IMG = re.compile(r'<img\b[^>]*>', re.I)
_SRC = re.compile(r'''(\ssrc\s*=\s*)(?:"([^"]*)"|'([^']*)'|([^\s>]+))''', re.I)
_ALT = re.compile(r'''\salt\s*=\s*(?:"([^"]*)"|'([^']*)')''', re.I)

# Topes por carpeta: si alguien abre una carpeta enorme (C:\, Documentos...) el programa no se
# queda colgado recorriendolo todo. El de carpetas hace falta porque puede haber miles de
# carpetas con muy pocas hojas.
MAX_HOJAS = 2000
MAX_CARPETAS = 20000

# Cabecera YAML al principio de una hoja (Obsidian, Jekyll...): entre dos lineas '---', con
# 'clave: valor' justo despues de la primera. Si alguna linea no parece YAML no cuenta: sera
# una hoja que empieza por una raya.
_CLAVE_YAML = r'''["'\w][^\n:]*:(?:[ \t][^\n]*)?\n'''
_CABECERA = re.compile(r'---[ \t]*\n((?:#[^\n]*\n)*' + _CLAVE_YAML
                       + r'(?:' + _CLAVE_YAML + r'|[ \t#\-\]}][^\n]*\n|\n)*?)'
                       + r'(?:---|\.\.\.)[ \t]*(?:\n|\Z)')

# Lineas que importan para encontrar el titulo: vallas de codigo (``` o ~~~) y '# Titulo'.
_VALLA_O_TITULO = re.compile(r'^(?: {0,3}(`{3,}|~{3,})([^\n]*)|#[ \t]+([^\n]+))$', re.M)


class _Renderizador(mistune.HTMLRenderer):
    """HTML de mistune, con colores en los bloques de codigo que dicen su lenguaje (```python).

    Pygments solo pone las clases de cada trozo (palabra clave, texto, comentario...); los
    colores estan en estilo.css, uno para cada tema. Sin lenguaje, el bloque sale sin colores:
    adivinarlo falla demasiado.
    """
    _formato = HtmlFormatter(nowrap=True)

    def block_code(self, code, info=None):
        lenguaje = info.strip().split(None, 1)[0] if info and info.strip() else ''
        if lenguaje:
            try:
                lexer = get_lexer_by_name(lenguaje)
            except ClassNotFound:
                lexer = None
            if lexer:
                clase = self.render_attrs({'class': 'language-' + safe_entity(lenguaje)})
                coloreado = highlight(code, lexer, self._formato)
                return f'<pre class="coloreado"><code{clase}>{coloreado}</code></pre>\n'
        return super().block_code(code, info)


class _Plegado(dict):
    """Tabla para str.translate: cada letra, en minuscula y sin tilde. Se va llenando con las que
    salen, porque calcularlas una a una en cada busqueda era lo mas lento de buscar."""

    def __missing__(self, codigo):
        letra = self[codigo] = unicodedata.normalize('NFD', chr(codigo))[0].lower()
        return letra


_PLEGADO = _Plegado()


def plegar(s):
    """Minusculas y sin tildes, un caracter por caracter (para buscar sin distinguir).

    Conserva la longitud del texto, asi las posiciones encontradas valen en el original.
    """
    return s.translate(_PLEGADO)


def decodificar(datos):
    """Texto de un fichero que puede estar en UTF-8, en UTF-16 (con su marca) o en ANSI."""
    if datos.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        t = datos.decode('utf-16', errors='replace')
    else:
        t = datos.decode('utf-8-sig', errors='replace')
        malos = t.count('\ufffd')
        # Si hay mas letras especiales mal que bien, no es un UTF-8 con algun byte estropeado:
        # es ANSI (el de Europa occidental, que es el de Windows en espanol y en ingles).
        if malos and malos >= sum(c > '\x7f' and c != '\ufffd' for c in t):
            t = datos.decode('cp1252', errors='replace')
    return t.replace('\r\n', '\n').replace('\r', '\n')


def titulo_de(texto):
    """El primer '# Titulo' de una hoja, sin contar la cabecera YAML ni los bloques de codigo
    (ahi un '# ...' es un comentario). None si no tiene."""
    cabecera = _CABECERA.match(texto)
    valla = ''   # la que abrio el bloque de codigo en el que se esta
    for m in _VALLA_O_TITULO.finditer(texto, cabecera.end() if cabecera else 0):
        marca, resto, titulo = m.groups()
        if titulo:
            if not valla:
                return re.sub(r'[*_`]', '', titulo).strip() or None
        elif valla:
            if marca.startswith(valla) and not resto.strip():
                valla = ''
        elif marca[0] == '~' or '`' not in resto:   # ```esto``` en una linea no abre bloque
            valla = marca
    return None


class Biblioteca:
    """Una carpeta abierta en El Atril."""

    def __init__(self, raiz):
        self.raiz = os.path.normpath(os.path.abspath(raiz))
        self.nombre = os.path.basename(self.raiz) or self.raiz
        self.truncada = False
        self._render = _Renderizador(escape=False)
        self._md = mistune.create_markdown(
            escape=False, renderer=self._render,
            plugins=['table', 'strikethrough', 'task_lists', 'url'])

    # --- Recorrido de la carpeta ---------------------------------------------------------

    def _recorrer(self):
        """Hojas y Excel de la carpeta: (hojas, excels, cortada). Las dos listas llevan
        (ruta relativa, os.DirEntry), y cortada dice si se ha llegado a algun tope.

        Va por niveles (primero la raiz, luego sus subcarpetas...): si hay que cortar, lo que
        falta es lo que esta mas hondo. Lo usan el panel y la vigilancia, para que los dos miren
        siempre lo mismo.
        """
        hojas, excels, cortada = [], [], False
        cola, vistas = deque([(self.raiz, '')]), 0
        while cola:
            if vistas >= MAX_CARPETAS:
                cortada = True
                break
            carpeta, rel = cola.popleft()
            vistas += 1
            try:
                with os.scandir(carpeta) as it:
                    entradas = list(it)
            except OSError:   # sin permiso, o ya no esta
                continue
            for e in entradas:
                nombre = e.name.lower()
                try:
                    es_carpeta = e.is_dir()
                except OSError:
                    es_carpeta = False
                if es_carpeta:
                    # Los enlaces a otras carpetas no se siguen: podrian dar vueltas sin fin.
                    if not (nombre.startswith('.') or nombre in CARPETAS_IGNORADAS
                            or e.is_symlink() or e.is_junction()):
                        cola.append((e.path, f'{rel}{e.name}/'))
                elif nombre.startswith('~$'):   # temporales de Office
                    continue
                elif nombre.endswith(EXTENSIONES_HOJA):
                    if len(hojas) < MAX_HOJAS:
                        hojas.append((rel + e.name, e))
                    else:
                        cortada = True
                elif nombre.endswith(EXTENSIONES_EXCEL) and len(excels) < MAX_HOJAS:
                    excels.append((rel + e.name, e))
        return hojas, excels, cortada

    # --- Acceso a un fichero -------------------------------------------------------------

    def ruta_absoluta(self, ruta):
        """Ruta absoluta de una ruta relativa, o None si se sale de la carpeta."""
        p = os.path.normpath(os.path.join(self.raiz, ruta))
        try:
            if os.path.commonpath([p, self.raiz]) != self.raiz:
                return None
        except ValueError:  # otra unidad
            return None
        return p

    # --- Vigilar cambios en disco (sin leer ningun fichero, solo fechas y tamanos) ------

    def firma_hoja(self, ruta):
        """Fecha y tamano de una hoja, o None si no existe. Cambia al guardarla."""
        p = self.ruta_absoluta(ruta)
        try:
            st = os.stat(p) if p else None
        except OSError:
            return None
        return f'{st.st_mtime_ns}-{st.st_size}' if st else None

    def firma_carpeta(self):
        """Huella de las hojas y Excel de la carpeta: cambia si alguno se crea, se borra, se
        renombra o se modifica. Usa os.scandir, que en Windows da la fecha de cada fichero sin
        abrirlo, asi que es rapida incluso con cientos de hojas."""
        hojas, excels, _ = self._recorrer()
        datos = []
        for ruta, e in hojas + excels:
            try:
                st = e.stat()
            except OSError:
                continue
            datos.append((ruta, st.st_mtime_ns, st.st_size))
        return str(hash(tuple(sorted(datos))))

    def texto(self, ruta):
        p = self.ruta_absoluta(ruta)
        if not p:
            return ''
        with open(p, 'rb') as f:
            return decodificar(f.read())

    # --- Lo que pide la pagina -----------------------------------------------------------

    @staticmethod
    def _ordenar(ficheros):
        """Rutas de lo que da _recorrer(): primero lo de la raiz, luego lo de cada subcarpeta."""
        return sorted((r for r, _ in ficheros),
                      key=lambda r: (r.count('/'), os.path.dirname(r).lower(), r.lower()))

    def _textos(self, hojas):
        """(ruta, texto) de cada hoja, en el orden del panel. Vacio si no se puede leer."""
        for r in self._ordenar(hojas):
            try:
                yield r, self.texto(r)
            except OSError:
                yield r, ''

    def listar(self):
        """Indice para el panel lateral: las hojas con su titulo y luego los Excel."""
        hojas, excels, self.truncada = self._recorrer()
        out = [dict(ruta=r, titulo=titulo_de(t) or os.path.basename(r), grupo=os.path.dirname(r),
                    tipo='md') for r, t in self._textos(hojas)]
        out += [dict(ruta=r, titulo=os.path.basename(r), grupo='Excel', tipo='xlsx')
                for r in self._ordenar(excels)]
        return out

    def inicio(self, indice):
        """Hoja que se abre al cargar la carpeta: un README/LEEME de la raiz, o la primera."""
        raiz = {f['ruta'].lower(): f['ruta'] for f in indice if f['tipo'] == 'md' and '/' not in f['ruta']}
        for nombre in HOJAS_INICIO:
            for ext in EXTENSIONES_HOJA:
                if nombre + ext in raiz:
                    return raiz[nombre + ext]
        hojas = [f['ruta'] for f in indice if f['tipo'] == 'md']
        return hojas[0] if hojas else None

    def leer(self, ruta):
        """HTML de una hoja, con sus imagenes dentro. Si lleva cabecera YAML, sale aparte
        como un bloque pequeno (para Markdown seria una raya y un titulo enorme)."""
        try:
            t, cabecera = self.texto(ruta), ''
            m = _CABECERA.match(t)
            if m:
                cabecera = f'<div class="cabecera">{self._render.block_code(m.group(1), "yaml")}</div>\n'
                t = t[m.end():]
            return cabecera + self._imagenes(ruta, self._md(t))
        except Exception as e:
            # Los textos los pone el JS en su idioma (data-t: clave de textos.json).
            return (f'<p><span data-t="hoja.error"></span> <code>{html.escape(ruta)}</code>: '
                    f'{html.escape(str(e))}</p>')

    def _imagenes(self, ruta, codigo):
        """Cambia el src de las imagenes de la carpeta por su contenido (data: URI).

        Vale para las de Markdown (![](foto.png)) y las de HTML (<img src="foto.png">). Las
        rutas son relativas a la hoja (o a la carpeta, si empiezan por '/'), como los enlaces.
        Las de internet (https:) no se cargan, para no conectarse a nada. Esas, y las que no se
        encuentran, se salen de la carpeta o son demasiado grandes, se cambian por un aviso con
        su texto alternativo.
        """
        base = os.path.dirname(ruta)
        gastado = 0

        def cambiar(m):
            nonlocal gastado
            etiqueta = m.group(0)
            s = _SRC.search(etiqueta)
            if not s:
                return etiqueta
            src = html.unescape(next(g for g in s.groups()[1:] if g is not None)).strip()
            if not src or src.lower().startswith('data:'):
                return etiqueta
            a = _ALT.search(etiqueta)
            alt = html.unescape(next((g for g in a.groups() if g is not None), '')) if a else ''
            if re.match(r'^https?:', src, re.I):
                # Las de internet no se cargan (El Atril no se conecta a nada): queda el aviso
                # con su texto. Si la imagen esta dentro de un enlace (las insignias de los
                # README), el enlace sigue funcionando.
                motivo = 'img.internet'
            elif re.match(r'^[a-z][a-z0-9+.-]*:', src, re.I) or src.startswith(('//', '\\')):
                motivo = 'img.fuera'
            else:
                rel = unquote(src.split('#', 1)[0].split('?', 1)[0])
                p = self.ruta_absoluta(rel.lstrip('/') if src.startswith('/') else os.path.join(base, rel))
                tipo = TIPOS_IMAGEN.get(os.path.splitext(rel)[1].lower())
                if not p or not os.path.isfile(p):
                    motivo = 'img.falta'
                elif not tipo:
                    motivo = 'img.tipo'
                else:
                    tam = os.path.getsize(p)
                    if tam > MAX_IMAGEN or gastado + tam > MAX_IMAGENES_HOJA:
                        motivo = 'img.grande'
                    else:
                        try:
                            with open(p, 'rb') as f:
                                datos = base64.b64encode(f.read()).decode('ascii')
                        except OSError:
                            motivo = 'img.error'
                        else:
                            gastado += tam
                            return (etiqueta[:s.start()] + f'{s.group(1)}"data:{tipo};base64,{datos}"'
                                    + etiqueta[s.end():])
            # El motivo es una clave de textos.json: el title lo pone el JS en su idioma.
            return (f'<span class="img-rota" data-t-title="{motivo}" data-src="{html.escape(src)}">'
                    f'🖼 {html.escape(alt or os.path.basename(src) or src)}</span>')

        return _IMG.sub(cambiar, codigo)

    def estado_enlace(self, ruta):
        """Que pasa al pinchar un enlace a un fichero de la carpeta que no es una hoja:

        'fichero' o 'carpeta' si se puede abrir, 'bloqueado' si no es de un tipo permitido
        (programas, scripts...), 'falta' si no existe o se sale de la carpeta.
        """
        p = self.ruta_absoluta(ruta)
        if not p:
            return 'falta'
        es_carpeta = os.path.isdir(p)
        if not es_carpeta and not os.path.isfile(p):
            return 'falta'
        # Windows se salta los puntos y espacios del final de un nombre, y ':' es un flujo de
        # datos: 'x.bat.' o 'x.bat::$DATA' son en realidad x.bat.
        if any(t.endswith(('.', ' ')) or ':' in t for t in p[len(self.raiz):].split(os.sep)):
            return 'bloqueado'
        if es_carpeta:
            return 'carpeta'
        return 'fichero' if os.path.splitext(p)[1].lower() in EXTENSIONES_PERMITIDAS else 'bloqueado'

    def abrir_externo(self, ruta):
        """Abre un fichero (o una carpeta, en el Explorador) con el programa que tenga
        asociado Windows. Nunca abre programas ni scripts: abrir un documento no debe
        poder ejecutar nada."""
        estado = self.estado_enlace(ruta)
        if estado not in ('fichero', 'carpeta'):
            return False
        p = self.ruta_absoluta(ruta)
        # Las carpetas, con la barra final: sin ella, si al lado de 'x' hay un 'x.bat',
        # Windows ejecuta ese en vez de abrir la carpeta.
        os.startfile(os.path.join(p, '') if estado == 'carpeta' else p)
        return True

    def buscar(self, q):
        """Busca q en todas las hojas. Devuelve por hoja el total y hasta 3 trozos de contexto.

        En los trozos, la coincidencia va entre los caracteres \\x01 y \\x02 para que la pagina
        la resalte sin tener que escapar HTML aqui.
        """
        fq = plegar(q)
        if not fq:
            return []
        res = []
        for ruta, t in self._textos(self._recorrer()[0]):
            ft = plegar(t)
            total = ft.count(fq)
            if not total:
                continue
            trozos = []
            i = ft.find(fq)
            while i >= 0 and len(trozos) < 3:
                a, b = max(0, i - 45), min(len(t), i + len(fq) + 55)
                s = t[a:b].replace('\n', ' ')
                k = i - a
                s = s[:k] + '\x01' + s[k:k + len(fq)] + '\x02' + s[k + len(fq):]
                trozos.append(('…' if a else '') + s + ('…' if b < len(t) else ''))
                i = ft.find(fq, i + 200)
            res.append(dict(ruta=ruta, titulo=titulo_de(t) or os.path.basename(ruta), total=total,
                            trozos=trozos))
        res.sort(key=lambda x: -x['total'])
        return res
