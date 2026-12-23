# Revision tecnica - El Atril

Notas locales de revision. **Este fichero no esta en el `.gitignore` del proyecto**: si no se
quiere publicar, anadir `revisor.md` antes del siguiente commit.

---

# REVISOR OPUS 5.6

Revision del 22-12-2026 sobre la v1.0. Solo lectura: no se ha cambiado nada. Lo **comprobado** se
ha reproducido con una carpeta inventada, el codigo real de `biblioteca.py` y la pagina real
abierta en Edge sin ventana. Lo **leido** sale del codigo.

**Resumen:** muy buen nivel y la limpieza del HTML aguanta. Lo urgente es el O1, porque rompe una
promesa del README ("los enlaces a programas y scripts no se abren nunca") en un programa que
descargan otras personas. Los tres fallos de anclas (O2 a O4) se notan mucho en documentos en
espanol.

## Errores

### O1. El bloqueo de programas se puede saltar (alta, comprobado)

`app/biblioteca.py:282`. La lista `EXTENSIONES_BLOQUEADAS` mira la extension del nombre tal como
viene escrito, pero Windows ignora los puntos y espacios del final:

- `[manual](prueba.bat.)` (con un punto al final): `os.path.isfile` dice que existe, la extension
  sale `.`, no esta en la lista y se devuelve `fichero`. Al abrirlo con `ShellExecute`, que es lo
  que usa `os.startfile`, **el `.bat` se ejecuta**. Reproducido con un `.bat` de prueba.
- `prueba.bat ` (espacio final, `%20` en el enlace) y `prueba.bat::$DATA` tambien pasan el filtro.
- Extensiones que faltan y ejecutan: `.pyz` y `.pyzw` (con Python instalado los abre `py.exe`),
  `.xll` y `.wll` (complementos de Office con codigo nativo), `.sh` (si Git los tiene asociados),
  `.ahk`, `.jnlp`, `.sct`, `.iso`, `.img`, `.vhd` y `.vhdx` (montan un disco).

Hace falta que alguien reparta una carpeta con el programa dentro y un enlace preparado, pero es
justo el caso que el README promete cubrir.
**Arreglo:** (1) rechazar cualquier ruta en la que un tramo acabe en punto o espacio o lleve `:`;
(2) cambiar la lista de prohibidas por una de **permitidas** (pdf, imagenes, csv, txt, docx, xlsx,
pptx, odt, html, zip, mp3, mp4...). Con una lista negra siempre faltara algo. Publicar una 1.0.1.

### O2. Los enlaces a un apartado con tilde no funcionan (alta, comprobado)

`app/web/app.js:221`. mistune codifica las tildes: `[ver](#instalación)` llega como
`#instalaci%C3%B3n`. Los enlaces a **otra** hoja se decodifican (linea 227), pero los de la misma
hoja no: se busca `instalacic3b3n`, no existe y el clic no hace nada. Cualquier indice en espanol
falla (instalacion, configuracion, version, descripcion...).
**Arreglo:** decodificar tambien ahi (`decodeURIComponent` dentro de un `try`). Lo mismo en
`mostrarReadme`, linea 295.

### O3. Apartados que se llaman como un boton de la barra (media, comprobado)

`app/web/app.js:216` y `265`. A cada titulo se le pone como `id` su texto, y la pagina ya usa ids
como `version`, `idioma`, `tema`, `titulo`, `letra`, `abrir`, `cerrar`, `atras`, `todas`, `doc` o
`lado`. Con un `## Version`, el enlace `#version` encuentra antes el boton de la barra y no se
mueve. Ademas el titulo hereda su estilo: un `# Titulo` sale en gris claro por la regla `#titulo`.
**Arreglo:** prefijo en los ids de la hoja (`h-version`) y que `salto()` busque solo dentro de
`#md`.

### O4. Dos apartados con el mismo nombre (baja, comprobado)

Con dos `## Uso`, los dos llevan `id="uso"`. GitHub llama al segundo `uso-1`, y los indices
generados lo enlazan asi: aqui no salta.
**Arreglo:** llevar la cuenta al poner los ids y anadir `-1`, `-2`...

### O5. Una carpeta enorme con pocas hojas se recorre entera cada 3 segundos (media, comprobado)

`app/biblioteca.py:102-112` y `147-168`. `MAX_HOJAS` limita las hojas **encontradas**, no las
carpetas recorridas. Abriendo una carpeta de programas con 463 hojas: 5 s para la lista, 7,4 s para
abrir y casi **1 s de recorrido de disco cada 3 s** mientras siga abierta. Con la raiz de un disco
sera mucho peor, y el comentario de la linea 53 dice que ese caso esta cubierto.
**Arreglo:** poner tambien un tope de carpetas o de tiempo (con el mismo aviso de lista cortada) y
espaciar la vigilancia segun lo que tarde: si una vuelta cuesta mas de 200 ms, mirar cada 30 s.

### O6. La cabecera YAML sale como un titulo gigante (media, comprobado)

Las hojas que empiezan con `---` / `name: ...` / `---` (Obsidian, Jekyll, notas de asistentes) se
ven como una raya y un titulo de segundo nivel con todo el bloque dentro, que ademas sale en el
indice lateral.
**Arreglo:** si el texto empieza por `---\n`, separar hasta el siguiente `---` antes de mistune y
ensenarlo como un bloque de codigo pequeno, o no ensenarlo.

### O7. Los ficheros que no son UTF-8 salen con simbolos raros (baja, comprobado)

`app/biblioteca.py:174`. Un `.md` en ANSI pierde tildes y enes, y uno en UTF-16 (lo que genera
`>` en PowerShell 5.1) sale ilegible.
**Arreglo:** mirar el BOM (`\xff\xfe`, `\xfe\xff`), probar UTF-8 estricto y, si falla, `cp1252`.

### O8. El titulo del panel puede salir de un bloque de codigo (baja, comprobado)

`app/biblioteca.py:187`. Una hoja sin `# Titulo` pero con un bloque que lleve `# comentario` sale
en el panel con ese comentario como nombre.
**Arreglo:** saltar lo que haya entre vallas de codigo al buscar el titulo.

### O9. `memoria.json` se escribe directamente (baja, leido)

`app/memoria.py:35` y `app/recientes.py:28`. Como cada `.md` abierto con doble clic es otra
ventana, dos procesos pueden coincidir: si uno lee mientras el otro escribe, `_leer()` devuelve
`{}` y guarda encima solo lo suyo, perdiendo tema, letra y posiciones. Un corte a mitad hace lo
mismo.
**Arreglo:** escribir en un temporal y `os.replace`.

## Mejoras

- **O10. Que Atras vuelva donde se estaba leyendo.** `volverA` siempre deja la hoja arriba del todo
  (o en el ancla). Guardar el `scrollTop` en la entrada del historial al salir de ella.
- **O11. Buscar en todas lee cada fichero dos veces.** `buscar()` llama a `listar()`, que ya lee
  todas las hojas para sacar el titulo, y luego las vuelve a leer. Con 74 hojas son 0,23 s, no
  urge; con cientos se notara. Basta una cache por ruta y firma (`mtime` + tamano).
- **O12. Rutas relativas que suben de mas.** En `resolver` (`app.js:42`), `../../x.md` desde la
  raiz acaba apuntando a `x.md` de la propia carpeta en vez de salir en gris. Y `/docs/x.md` se
  toma como relativa a la hoja, cuando en GitHub es relativa a la raiz.
- **O13. Extensiones `.markdown` y `.mdown`.** No se listan.
