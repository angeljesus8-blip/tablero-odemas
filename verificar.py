#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Revisa el tablero antes de subirlo. Falla si encuentra algo que ya rompió antes.

    python verificar.py            # revisa todo
    python verificar.py --staged   # solo lo que va en el commit (para el hook)

Cada regla existe porque un error real llegó a producción. La fecha dice cuál.
"""
import collections, glob, io, json, os, re, subprocess, sys, tempfile

BASE = os.path.dirname(os.path.abspath(__file__))
HTML = ['index.html', 'tablero.html', 'captura_series.html', 'admin.html',
        'comisiones.html', 'horarios.html']
# actualizar_datos.html se retiró el 26-sep-2026 (en la 1217, el 22-sep): quedó
# una página mínima que manda a Admin, sin cargas ni sesión. Por eso ya no está
# en estas listas.
# En la tienda de origen, `horarios.html` era una copia de otra carpeta y esta
# lista comprobaba que no se separaran. Aquí no hay tal original: el archivo se
# edita en este repo y punto. Vacía y NO borrada, porque la regla sigue siendo
# util el dia que una pagina vuelva a tener una fuente fuera del repo — y una
# entrada que apunta a un archivo que no existe hace que `r_copias` calle: se
# lee como que comprueba algo, y no comprueba nada.
COPIAS = {}
# Páginas que se PUBLICAN pero no son la app: no las sirve el service worker ni
# se enlazan desde el menú. No entran en HTML porque no deben obligar a subir
# VERSION —no llegan a ningún celular por esa vía— pero sí tienen que pasar por
# sintaxis, secretos y datos personales: se publican igual de expuestas.
#
# Hoy no hay ninguna: la única que hubo (`accesorios_tecnico.html`) se fue con
# el módulo de Mr Fix el 1-sep-2026. Si añades una, ponla aquí — esa página se
# subió un día sin que nada la revisara, y de ahí viene esta lista.
SUELTOS = []
# En la tienda de origen aquí iban las copias del Apps Script, que se publicaban
# como cualquier archivo y podían llevar una llave dentro. Esta copia no tiene
# Apps Script: todo vive en Supabase. La lista se queda vacía y no borrada por
# lo mismo que COPIAS — nombrar archivos que no existen es pedirle a la regla
# que calle.
GS = []

# El proyecto de Supabase de la tienda de la que salió esta copia. Está escrito
# aquí a propósito: es un identificador público —va en la URL de cada llamada
# desde el navegador— y lo que hace falta es reconocerlo para no publicar una
# copia que le escriba encima. Ver r_proyecto().
ORIGEN = 'rjdrljtujbwooejrpyqv'

# Lo que puede abrir una línea dentro de un CREATE TABLE sin ser una columna.
# El tipo NO se compara contra una lista de tipos conocidos: `imagen bytea` no
# estaba en la que había y esa columna quedaba invisible, que es peor —una
# columna que la regla no ve, la da por inexistente—. Se acepta cualquier tipo
# y se descartan estas palabras.
NO_COLUMNA = {'primary', 'unique', 'constraint', 'foreign', 'check', 'exclude',
              'like', 'references', 'deferrable', 'initially', 'not', 'default', 'on'}

fallas, avisos = [], []
def falla(regla, msg): fallas.append((regla, msg))
def aviso(regla, msg): avisos.append((regla, msg))
def leer(p):
    try: return io.open(os.path.join(BASE, p), encoding='utf-8').read()
    except OSError: return None

def scripts_de(html):
    """El JS embebido, sin los <script src=...>."""
    return '\n;\n'.join(re.findall(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', html, re.S))


def zonas_script(html):
    """(inicio, fin) de cada bloque de JS embebido, en offsets del ARCHIVO.

    scripts_de() concatena y pierde la posición original, así que lo que se
    reporte con sus números manda a la línea equivocada del .html. Para avisar
    de algo hay que poder decir dónde está.
    """
    return [(m.start(1), m.end(1)) for m in
            re.finditer(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', html, re.S)]


def _fin_cadena(s, j):
    """Posición justo después de la comilla que cierra la cadena abierta en j."""
    q, k = s[j], j + 1
    while k < len(s):
        if s[k] == '\\':
            k += 2; continue
        if s[k] == q:
            return k + 1
        if s[k] == '\n':          # cadena sin cerrar: no nos tragamos el resto
            return k
        k += 1
    return len(s)


def _fin_template(s, j):
    """Igual para `plantillas`, saltando el código de cada ${...}."""
    k = j + 1
    while k < len(s):
        c = s[k]
        if c == '\\':
            k += 2; continue
        if c == '`':
            return k + 1
        if c == '$' and k + 1 < len(s) and s[k + 1] == '{':
            prof, m = 0, k + 1
            while m < len(s):
                if s[m] == '{':
                    prof += 1
                elif s[m] == '}':
                    prof -= 1
                    if prof == 0:
                        break
                elif s[m] in '"\'':
                    m = _fin_cadena(s, m); continue
                elif s[m] == '`':
                    m = _fin_template(s, m); continue
                m += 1
            k = m + 1; continue
        k += 1
    return len(s)


# Tras uno de estos, una "/" abre una expresión regular; tras un identificador,
# un número o un ")", es una división.
_ANTES_DE_REGEX = set('(,=:[!&|?{};+-*%~^<>')
_PALABRAS_REGEX = ('return', 'typeof', 'instanceof', 'in', 'of', 'new', 'delete',
                   'void', 'throw', 'case', 'do', 'else', 'yield', 'await')


def _abre_regex(s, j, anterior):
    if anterior == '' or anterior in _ANTES_DE_REGEX:
        return True
    izq = s[:j].rstrip()
    for w in _PALABRAS_REGEX:
        if izq.endswith(w):
            antes = izq[:-len(w)]
            if not antes or not (antes[-1].isalnum() or antes[-1] in '_$'):
                return True
    return False


def _fin_regex(s, j):
    k, en_clase = j + 1, False
    while k < len(s):
        c = s[k]
        if c == '\\':
            k += 2; continue
        if c == '\n':                 # no era una regex después de todo
            return j + 1
        if c == '[':
            en_clase = True
        elif c == ']':
            en_clase = False
        elif c == '/' and not en_clase:
            k += 1
            while k < len(s) and s[k].isalpha():   # banderas: gimsuy
                k += 1
            return k
        k += 1
    return len(s)


def cierre_de_bloque(s, i):
    """Contenido del bloque {...} que abre en s[i]. Devuelve (cuerpo, pos_cierre).

    Cuenta solo las llaves que son código: se salta las de dentro de cadenas,
    plantillas, comentarios y expresiones regulares. Contarlas a secas parece
    que funciona hasta que aparece un `catch(e){ log('}') }`, donde el bloque
    cerraría en la llave del texto y el cuerpo quedaría partido a la mitad —y
    esta función decide si un catch está vacío, así que equivocarse ahí es
    dejar pasar justo lo que se está buscando.
    """
    prof, j, anterior = 0, i, ''
    n = len(s)
    while j < n:
        c = s[j]

        if c == '/' and j + 1 < n and s[j + 1] == '/':
            k = s.find('\n', j)
            if k < 0:
                break
            j = k; continue

        if c == '/' and j + 1 < n and s[j + 1] == '*':
            k = s.find('*/', j + 2)
            j = n if k < 0 else k + 2
            continue

        if c in '"\'':
            j = _fin_cadena(s, j); anterior = c; continue

        if c == '`':
            j = _fin_template(s, j); anterior = c; continue

        if c == '/' and _abre_regex(s, j, anterior):
            j = _fin_regex(s, j); anterior = '/'; continue

        if c == '{':
            prof += 1
        elif c == '}':
            prof -= 1
            if prof == 0:
                return s[i + 1:j], j

        if not c.isspace():
            anterior = c
        j += 1
    return s[i + 1:], n


# ── 1 · Sintaxis ────────────────────────────────────────────
def r_sintaxis():
    node = None
    for cand in ('node', 'node.exe'):
        try:
            subprocess.run([cand, '--version'], capture_output=True, timeout=10)
            node = cand; break
        except (OSError, subprocess.SubprocessError):
            pass
    if not node:
        aviso('sintaxis', 'node no está instalado: no se pudo validar el JS')
        return
    for p in HTML + SUELTOS:
        s = leer(p)
        if s is None: continue
        f = tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8')
        f.write(scripts_de(s)); f.close()
        # Sin text=True: en Windows lo decodifica en cp1252 y REVIENTA si el
        # mensaje trae un emoji o un acento — o sea justo cuando hay un error
        # que reportar. El verificador se caía con un traceback en vez de decir
        # dónde estaba el fallo. (20-ago-2026)
        r = subprocess.run([node, '--check', f.name], capture_output=True)
        os.unlink(f.name)
        if r.returncode:
            err = r.stderr.decode('utf-8', 'replace')
            # La 1ª línea es la ruta del temporal; la 2ª, el código con el fallo,
            # y la que dice QUÉ pasa viene después. Se dan las dos útiles.
            lineas = [l.strip() for l in err.splitlines() if l.strip()]
            detalle = next((l for l in lineas if 'Error' in l), '')
            donde = lineas[1][:70] if len(lineas) > 1 else ''
            falla('sintaxis', '%s: %s  —  cerca de: %s' % (p, detalle[:90], donde))


# ── 2 · Funciones usadas sin definir ────────────────────────
# 1-ago-2026: se usó gasPost() en captura_series.html sin haberlo definido.
# Cada venta moría con ReferenceError dentro de un try/catch que lo tomaba por
# "sin conexión", así que la app decía que guardaba. No llegó nada a la hoja.
def r_helpers():
    for p in HTML:
        s = leer(p)
        if s is None: continue
        js = scripts_de(s)
        usados = set(re.findall(r'\b([a-zA-Z_][\w]*)\s*\(', js))
        definidos = set(re.findall(r'function\s+([a-zA-Z_][\w]*)', js))
        definidos |= set(re.findall(r'(?:const|let|var)\s+([a-zA-Z_][\w]*)\s*=\s*(?:function|\()', js))
        definidos |= set(re.findall(r'(?:const|let|var)\s+([a-zA-Z_][\w]*)\s*=\s*[a-zA-Z_$][\w]*\s*=>', js))
        # Solo vigilamos los helpers propios del proyecto: lo demás es ruido
        # (APIs del navegador, librerías, métodos).
        propios = {'gasPost', 'gasQS', 'gasPedir', 'gasJsonp', 'jsonp', 'catJsonp',
                   'avisoNube', 'guardarInvCache', 'pintarUpdated', 'segSelector',
                   'desgloseHtml', 'msiInfo', 'vigenteHoy', 'promoActiva'}
        faltan = (usados & propios) - definidos
        if faltan:
            falla('helpers', '%s usa sin definir: %s' % (p, ', '.join(sorted(faltan))))

        """Y las que ESTABAN y ya no estan, si se siguen usando.

        24-ago-2026: `accVerCrudo`, `accBotonCrudo` y `accAvisoFecha` se borraron
        sin querer al reemplazar un bloque de codigo, y siguieron llamandose. La
        pantalla dejo de leer tickets —la excepcion caia en el catch del OCR y
        salia «no se pudo leer»— y esto paso el verificador y se publico dos
        veces.

        La lista `propios` de arriba es fija y de trece nombres, escrita hace
        meses: ninguna funcion creada despues estaba vigilada. Ampliarla a mano
        deja el mismo agujero para la siguiente.

        Comparar con el commit anterior no necesita lista: lo que ayer existia y
        hoy no, y se sigue llamando, esta roto seguro. No caza una funcion que
        nunca existio —para eso esta `propios`— pero si el caso de hoy, que es
        borrar algo que estaba."""
        try:
            r = subprocess.run(['git', 'show', 'HEAD:./' + p], cwd=BASE,
                               capture_output=True, timeout=20,
                               encoding='utf-8', errors='replace')
            antes_js = scripts_de(r.stdout or '') if r.returncode == 0 else ''
        except (OSError, subprocess.SubprocessError):
            antes_js = ''
        if antes_js:
            antes_def = set(re.findall(r'function\s+([a-zA-Z_][\w]*)', antes_js))
            antes_def |= set(re.findall(r'(?:const|let|var|window\.)\s*([a-zA-Z_][\w]*)\s*=\s*(?:async\s+)?function', antes_js))
            ahora_def = set(definidos)
            ahora_def |= set(re.findall(r'window\.([a-zA-Z_][\w]*)\s*=\s*(?:async\s+)?function', js))
            borradas = (antes_def - ahora_def) & usados
            if borradas:
                falla('helpers', '%s BORRA funciones que sigue usando: %s. La pantalla '
                                 'revienta en cuanto se llame a una — y si es dentro de un '
                                 'catch, se ve como «no se pudo leer» y no como un fallo.'
                      % (p, ', '.join(sorted(borradas))))


# ── 3 · Versión del service worker ──────────────────────────
# 1-ago-2026: se cambiaron seis .html y no se subió VERSION. Los celulares
# siguieron con la copia cacheada y NINGÚN arreglo llegó, aunque Pages ya
# sirviera lo nuevo. Se depuró durante horas sobre una versión que nadie tenía.
def r_version(staged):
    sw = leer('sw.js')
    if sw is None:
        falla('sw', 'no se encontró sw.js'); return
    m = re.search(r"const VERSION\s*=\s*'([^']+)'", sw)
    if not m:
        falla('sw', 'no se pudo leer VERSION de sw.js'); return
    ver = m.group(1)

    cambiados = git_cambiados(staged)
    if not cambiados: return
    # Solo los archivos que SIRVE el service worker. Un .html que no está en
    # `HTML` ni en el precache no llega a ningún celular por esa vía, así que
    # exigir que suba VERSION es hacer saltar la regla por algo correcto — y una
    # regla que avisa de lo correcto se acaba ignorando. (17-ago-2026, con
    # `prueba_ticket.html`, que es una página suelta de medición.)
    precache = set(re.findall(r"'\./([^']+)'", sw))
    tocaron_app = [c for c in cambiados
                   if (c.endswith('.html') or c.endswith('datos.js'))
                   and (c in HTML or c in precache)]
    if tocaron_app and 'sw.js' not in cambiados:
        falla('sw', 'cambiaron %s pero VERSION sigue en %s. Súbela en sw.js o los '
                    'celulares no reciben nada.' % (', '.join(tocaron_app[:3]), ver))

    # Todo lo precacheado tiene que existir: un 404 rompe la instalación entera.
    for arch in re.findall(r"'\./([^']+)'", sw):
        if not os.path.exists(os.path.join(BASE, arch)):
            falla('sw', 'sw.js precachea "%s" y ese archivo no existe' % arch)


# ── 3b · Copias de archivos que se editan en otro lado ──────
# 4-ago-2026: el planeador de horarios pasó a abrirse dentro del tablero, así que
# ahora existe en dos carpetas. Editar una y olvidar la otra deja al equipo viendo
# un horario y al gerente otro, sin ninguna señal de que están desfasados.
# Solo avisa: en GitHub Actions se clona un repo sin 02_Equipo al lado, y ahí no
# hay contra qué comparar.
def r_copias():
    for copia, origen in COPIAS.items():
        a, b = leer(copia), leer(origen)
        if a is None:
            falla('copia', 'falta %s (se copia de %s)' % (copia, origen)); continue
        if b is None: continue   # la fuente no está en esta máquina
        if a != b:
            aviso('copia', '%s no es igual a %s. Vuelve a copiarla o el horario '
                           'del tablero se queda atrás.' % (copia, origen))


# ── 3b-ante · Quién lleva la tienda, dicho en cuatro archivos ──
# `tablero.html` decide con `PUESTOS_GESTION` quién ve Resurtir, `horarios.html`
# con `PUESTOS_GESTION_H` quién ve el horario del equipo, `comisiones.html` con
# `PUESTOS_GESTION_C` quién ve las comisiones de todos, y `captura_series.html`
# con `_PUESTOS_GESTION_CS` quién ve el ✏️ de corregir una venta. Es la MISMA
# pregunta escrita cuatro veces, y no se puede compartir: estas pantallas no
# tienen ningún archivo de JS en común.
#
# Si las listas se separan, ascender a alguien le abre una cosa y no la otra
# —o peor, se le quita el horario del equipo y sigue viendo los pedidos—, sin
# ningún error y sin nadie que ate el síntoma a cuatro listas distintas.
def r_puestos_gestion():
    def lista(archivo, nombre):
        txt = leer(archivo)
        if txt is None: return None
        m = re.search(r'(?:const|let|var)\s+' + nombre + r'\s*=\s*\[(.*?)\]', txt, re.S)
        if not m: return None
        return sorted(re.findall(r"'([^']+)'", m.group(1)))

    esperadas = [('horarios.html',       'PUESTOS_GESTION_H'),
                 ('comisiones.html',     'PUESTOS_GESTION_C'),
                 ('captura_series.html', '_PUESTOS_GESTION_CS')]

    a = lista('tablero.html', 'PUESTOS_GESTION')
    if a is None:
        falla('puestos', 'no encuentro PUESTOS_GESTION en tablero.html'); return
    for archivo, nombre in esperadas:
        b = lista(archivo, nombre)
        if b is None:
            falla('puestos', 'no encuentro %s en %s: sin ella, esa pantalla '
                             'decide quién ve qué por otra regla' % (nombre, archivo))
        elif a != b:
            falla('puestos', 'los puestos que llevan la tienda no coinciden: '
                             'tablero.html %s vs %s %s' % (a, archivo, b))


# ── 3b-bis · La sesión, separada por app ────────────────────
def r_sesion_prefijada():
    """Las tres claves de sesión llevan el prefijo de la app. Siempre.

    14-sep-2026. `localStorage` es POR ORIGEN, no por carpeta: todo lo que se
    publica bajo el mismo usuario de GitHub Pages —los dos tableros, el
    planeador, el showroom— comparte un solo almacén. Los cachés ya iban
    prefijados (`hes1217_inv_cache` vs `odemas_inv_cache`); las tres claves de
    SESIÓN no, y son justo las que dicen qué tienda y quién eres.

    Con eso, abrir el tablero multi-tienda dejaba su `hes_store` escrito para el
    de al lado, que ni siquiera usa la misma base de datos. Nada avisaba: la
    sesión parecía válida y la pantalla se pintaba con la tienda equivocada.

    Una sola clave sin prefijo que vuelva a colarse basta para reabrirlo, así que
    lo que se prohíbe es el literal a secas. El fallo tardaría semanas en
    aparecer y no se parecería a su causa.
    """
    CLAVES = ('store', 'empleado', 'role')
    # `horarios.html` es el caso aparte: se publica en los DOS tableros y en el
    # planeador suelto, así que no puede llevar el prefijo escrito — lo deduce de
    # la ruta. Que lo siga deduciendo se comprueba abajo, no aquí.
    for p in [f for f in HTML + SUELTOS if os.path.basename(f) != 'horarios.html']:
        s = leer(p)
        if s is None: continue
        malas = sorted(set(re.findall(r"(?<![\w-])hes_(%s)\b" % '|'.join(CLAVES), s)))
        if malas:
            falla('sesion', '%s usa hes_%s sin prefijo de app. Todas las apps del '
                            'mismo origen comparten localStorage: sin prefijo, el '
                            'otro tablero te pisa la sesión y nada avisa. Usa '
                            'odemas_%s.' % (p, ', hes_'.join(malas), malas[0]))

    # Y el que lo deduce, que lo siga deduciendo por los dos lados.
    h = leer('horarios.html')
    if h is not None:
        if 'prefijoDelTablero_' not in h:
            falla('sesion', 'horarios.html ya no deduce el prefijo de la ruta: se '
                            'publica en los dos tableros, y con el prefijo escrito '
                            'uno de los dos leería la sesión del otro')
        for ruta in ('/tablero-hes1217/', '/tablero-odemas/'):
            if ruta not in h:
                falla('sesion', 'horarios.html no reconoce la ruta %s: en ese '
                                'tablero dejaría de heredar la sesión y pediría '
                                'login sin motivo' % ruta)


# ── 3c · El cupo de preventa, en sus dos sitios ─────────────
# 5-ago-2026: el cupo vive en la const PREVENTA (lo que ve el asesor) y en la
# tabla preventa_cupo de Supabase (el tope que frena dos apartados a la vez).
# Subir uno y olvidar el otro deja al tablero ofreciendo una pieza que la base
# va a rechazar —o peor, al revés—. El .sql se genera con preventa_cupo_gen.py.
def r_cupo():
    sql = leer('supabase_preventa_cupo.sql')
    if sql is None: return            # todavía no se ha generado
    html = leer('tablero.html')
    if html is None: return
    m = re.search(r'const PREVENTA = \[(.*?)\n\];', html, re.S)
    if not m:
        # 8-ago-2026: la preventa de la Pura 90S terminó —los equipos llegaron—
        # y con ella se retiró la lista fija de SKUs con cupo. La tabla
        # `preventa_cupo` y su trigger se conservan en Supabase para la próxima
        # preventa; mientras no haya una, no hay nada que comparar.
        return
    enHtml = {sku: int(n) for sku, n in
              re.findall(r"sku:'(\d+)'.*?cupo:(\d+)", m.group(1))}
    enSql  = {sku: int(n) for sku, n in
              re.findall(r"\(\s*'\d+',\s*'(\d+)',\s*(\d+)\s*\)", sql)}
    if not enSql:
        falla('cupo', 'supabase_preventa_cupo.sql no trae ningún cupo'); return
    for sku in sorted(set(enHtml) | set(enSql)):
        a, b = enHtml.get(sku), enSql.get(sku)
        if a != b:
            falla('cupo', 'SKU %s: tablero.html dice %s y el .sql dice %s. '
                          'Corre preventa_cupo_gen.py' % (sku, a, b))


def r_preventa_sb():
    """La preventa dejó la hoja el 7-ago-2026. Estas tres cosas son las que, si
    se deshacen por descuido, no dan error: dan apartados que desaparecen de la
    pantalla o cupos contados sobre datos viejos."""
    html = leer('tablero.html')
    if html is None: return

    # 1 · Nada de preventa puede volver a escribirse en la hoja. Un apartado que
    #     entre por el Apps Script no lo lee nadie: no aparece en el tablero, no
    #     cuenta para el cupo, y su pieza se vende dos veces.
    for modo in ('apartado_add', 'apartado_estatus', 'apartado_del'):
        if 'modo=' + modo in html:
            falla('preventa', 'tablero.html vuelve a llamar modo=%s. La preventa '
                              'va a Supabase: usa apartado_guardar / apartado_estatus.' % modo)

    # 2 · aplicarTodo solo puede aceptar apartados de Supabase. Sin el candado
    #     __sb, la respuesta del Apps Script llega ~7 s después y borra de la
    #     pantalla el apartado recién guardado.
    m = re.search(r'if\s*\((.{0,40}?)Array\.isArray\(d\.apartados\)\)', html)
    if not m:
        falla('preventa', 'no encontré dónde aplicarTodo aplica los apartados en tablero.html')
    elif '__sb' not in m.group(1):
        falla('preventa', 'aplicarTodo acepta apartados sin comprobar d.__sb: los del '
                          'Apps Script salen de una hoja que ya nadie escribe y pisarían '
                          'lo que el asesor acaba de guardar.')

    # 3 · Las escrituras van firmadas. Sin p_token la base responde
    #     no_autorizado, y eso sale como "no se pudo guardar" sin decir por qué.
    if 'sbEscribir' in html and 'p_token: GAS_TOKEN' not in html:
        falla('preventa', 'sbEscribir dejó de mandar p_token: toda escritura de '
                          'preventa se va a rechazar con no_autorizado.')

    cap = leer('captura_series.html')
    if cap is not None and 'apartado_entregar' in cap and 'p_token' not in cap:
        falla('preventa', 'captura_series.html llama apartado_entregar sin p_token.')


def r_cargas_sb():
    """Las cargas del Excel dejaron la hoja el 7-ago-2026. Estas dos cosas, si
    se deshacen, no dan error: dan datos viejos con cara de actuales."""
    # 1 · Ninguna pantalla puede volver a mandar una carga al Apps Script. Si lo
    #     hiciera, el Excel iría a una hoja que ya nadie lee y el tablero
    #     seguiría con el inventario del día anterior — sin avisar de nada.
    for archivo in ('admin.html',):
        s = leer(archivo)
        if s is None: continue
        for tipo in ("tipo:'catalogo'", "tipo:'catalogo_ref'", "tipo:'exhibicion'",
                     "tipo:'promos'", "tipo:'comisiones'"):
            if tipo in s:
                falla('cargas', '%s vuelve a mandar %s al Apps Script. Las cargas van '
                                'a Supabase: usa carga_catalogo / carga_promos / …'
                      % (archivo, tipo))

    # 2 · El stock solo se acepta de Supabase. El `modo=todo` del Apps Script
    #     también trae inventario, pero de una hoja que ya no recibe el Excel:
    #     un stock viejo no es un dato incompleto, es uno falso.
    html = leer('tablero.html')
    if html is None: return
    m = re.search(r'(.{0,30})aplicarInventario\(d\.inventario\)', html)
    if not m:
        falla('cargas', 'no encontré dónde aplicarTodo aplica el inventario en tablero.html')
    elif '__sb' not in m.group(1):
        falla('cargas', 'aplicarTodo acepta inventario sin comprobar d.__sb: el del '
                        'Apps Script sale de una hoja que ya no recibe el Excel y '
                        'diría que hay piezas que ya se vendieron.')


def r_lectura_con_escritura():
    """Si Admin ESCRIBE algo en Supabase, tiene que LEERLO de Supabase.

    7-ago-2026: las escrituras de EOL, avisos, combos y comisiones se movieron en
    v125 y las cuatro listas siguieron leyendo del Apps Script — o sea de la hoja
    que ya no recibe nada. El gerente agregaba un EOL y la lista seguía enseñando
    la de antes; lo borraba y seguía ahí. No da error: da una pantalla que miente
    sobre lo que acabas de hacer.

    Es el mismo fallo que costó las dos fugas de la fase 2, repetido. Por eso
    ahora lo vigila una regla en vez de la memoria de nadie."""
    s = leer('admin.html')
    if s is None: return
    # (modo del Apps Script, función de Supabase que ya escribe ese dato)
    PARES = [('eol_cloud',    'eol_guardar'),
             ('avisos_cloud', 'aviso_guardar'),
             ('bundles',      'bundle_guardar'),
             ('comisiones',   'carga_comisiones')]
    for modo, escritura in PARES:
        if escritura in s and ("gasQS('modo=%s'" % modo) in s:
            falla('lectura', 'admin.html escribe %s en Supabase pero sigue leyendo '
                             'modo=%s del Apps Script: la lista enseñaría lo de la hoja, '
                             'que ya no recibe nada.' % (escritura, modo))


def r_porteros():
    """Una condición de permiso se pregunta desde UN solo sitio.

    17-ago-2026: «Ventas del día» se abrió a gerente y subgerente, pero solo en
    `updateDownloadAccess` —el que ENSEÑA el botón—. El `onclick` tenía su propia
    copia de la condición, con la versión vieja. El botón aparecía y al tocarlo
    decía "no tienes permiso", con el gerente delante.

    Es la misma lección de `seccionVisible_` en tablero.html, que existe porque
    esconder una sección son cuatro sitios y basta olvidar uno. La diferencia es
    que aquí nadie lo recordaba, así que ahora lo cuenta esta regla.

    No mira nombres de función: cuenta cuántas veces se COMPARA la constante. Si
    sale de una función, aparece una vez (en la función) y las demás la llaman.

    Solo vigila las constantes de SESIÓN —las que traen un valor de la config y
    se comparan contra el estado actual—, no las banderas booleanas ya
    calculadas. Se probó con `PUEDE_GESTIONAR` y da falso positivo:
    `confirmarPuesto()` hace `if(antes !== PUEDE_GESTIONAR)` para detectar un
    cambio, que no es decidir un permiso. Una regla que avisa de algo correcto
    se acaba ignorando, y entonces no avisa de nada.

    A esa bandera la cubren las pruebas del bloque 7 de `casos_tablero.js`, que
    comprueban los cuatro consultantes de `seccionVisible_`."""
    PERMISOS = [('captura_series.html', 'DESCARGA_AUTORIZADA')]
    for arch, const in PERMISOS:
        s = leer(arch)
        if s is None: continue
        # Comparaciones y usos en condición, no la declaración ni los comentarios
        js = scripts_de(s)      # devuelve un str, no una lista: no lo "juntes"
        js = re.sub(r'/\*[\s\S]*?\*/', '', js)
        js = re.sub(r'(?m)//.*$', '', js)
        usos = len(re.findall(r'[=!]==?\s*' + const + r'\b', js)) \
             + len(re.findall(r'\b' + const + r'\s*[=!]==?', js)) \
             + len(re.findall(r'(?:\|\||&&|\(|!)\s*' + const + r'\b(?!\s*[=:])', js))
        if usos > 1:
            falla('porteros', '%s decide con %s en %d sitios. Sácalo a UNA función '
                              'y que los demás la llamen: si no, cambiar uno deja el '
                              'otro con la regla vieja y el botón aparece pero no '
                              'deja pasar.' % (arch, const, usos))


def r_join_sql():
    """`FROM a, b LEFT JOIN c` asocia el JOIN a `b`, no a `a`.

    Cometido DOS VECES en dos días (18 y 19-ago-2026), en
    `supabase_venta_exhibicion.sql` y en `supabase_accesorios_reporte.sql`. La
    coma y el JOIN mezclados leen bien pero significan otra cosa: Postgres
    responde «invalid reference to FROM-clause entry for table a».

    Al menos este falla ruidosamente al pegar. Se vigila igual porque cuesta un
    viaje de ida y vuelta cada vez, y el arreglo siempre es el mismo: CROSS
    JOIN explícito, después del JOIN."""
    for p in sorted(glob.glob(os.path.join(BASE, '*.sql'))):
        s = leer(os.path.basename(p))
        if s is None: continue
        sin_com = re.sub(r'/\*[\s\S]*?\*/', '', s)
        sin_com = re.sub(r'(?m)^\s*--.*$', '', sin_com)
        # `FROM tabla alias, …` y nada más. Sin acotarlo así, el `from` de
        # `extract(year from …)` se toma por una cláusula FROM y la regla salta
        # sobre SQL correcto — que es como se acaba ignorando una regla.
        for m in re.finditer(r'(?i)\bFROM\s+(?:public\.)?\w+\s+\w+\s*,[^;\n]*', sin_com):
            cola = sin_com[m.end():m.end() + 400]
            corte = re.search(r'(?i)\b(WHERE|GROUP\s+BY|ORDER\s+BY|HAVING|\)\s*$)', cola)
            if corte: cola = cola[:corte.start()]
            if re.search(r'(?i)\b(LEFT|RIGHT|INNER|FULL)?\s*JOIN\b', cola):
                falla('join', '%s: «%s…» mezcla coma y JOIN. El JOIN se asocia a la '
                              'ÚLTIMA tabla de la coma, no a la primera. Usa CROSS JOIN '
                              'explícito y ponlo DESPUÉS del JOIN.'
                              % (os.path.basename(p), m.group(0).strip()[:60]))
                break


def r_contrato_sql():
    """Aviso: si cambia lo que DEVUELVE una función SQL, mirar quién la consume.

    17-ago-2026: `exh_vendida` pasó a traer el excedente ya descontado. El campo
    seguía llegando perfecto y el tablero seguía restándolo por su cuenta, así
    que la resta se anulaba y el aparador marcaba una pieza ya vendida. No dio
    ningún error: dio un número.

    Es el reverso de la regla de migrar lecturas —allí faltaba un campo, aquí
    sobraba una cuenta— y las dos veces el dato se ve bien.

    Esto NO se puede bloquear: hace falta criterio para saber si el consumidor
    necesita cambiar. Solo pone la pregunta delante en el momento en que se está
    tocando, que es cuando sale barata."""
    cambiados = git_cambiados(staged='--staged' in sys.argv)
    sqls = [c for c in cambiados if c.endswith('.sql')]
    if not sqls: return
    htmls = ['tablero.html', 'captura_series.html', 'admin.html',
             'comisiones.html']
    for sql in sqls:
        s = leer(sql)
        if s is None: continue
        for m in re.finditer(r'FUNCTION\s+public\.(\w+)\s*\([^)]*\)\s*\n?\s*RETURNS\s+TABLE\s*\(([^;]*?)\)\s*\n\s*LANGUAGE',
                             s, re.I):
            fn, cuerpo = m.group(1), m.group(2)
            campos = re.findall(r'(?m)^\s*(\w+)\s+\w', cuerpo)
            quien = [h for h in htmls if (leer(h) or '').find(fn) >= 0]
            if quien and campos:
                aviso('contrato', '%s cambia lo que devuelve %s (%s). Lo leen: %s. '
                                  'Comprueba que devuelve los MISMOS campos Y que '
                                  'significan lo mismo — un campo que cambia de '
                                  'sentido no da error, da un número falso.'
                                  % (sql, fn, ', '.join(campos[:6]), ', '.join(quien)))


def r_preventa_stock():
    """La lectura del inventario y el corte tienen que contar las ventas con el
    MISMO filtro. Si se separan no da error: da stock inventado.

    `inventario_vivo` calcula `vendido = total - corte`. Las entregas de
    preventa se excluyen porque el POS ya descontó esas piezas al cobrar el
    apartado. Pero el corte se DESPEJA de ese mismo total, así que si uno
    excluye y el otro no, cada entrega resta una venta normal del conteo y el
    tablero enseña piezas que no están."""
    FILTRO = 'a.venta_id = v.id'
    # Eran 3 y 2: `inventario_vivo` mas los dos de `cargar_cortes`, que despejaba
    # el corte del mismo total. `cargar_cortes` traia ese total del Apps Script y
    # aqui esta DESACTIVADA —devuelve un texto y ya—, asi que no tiene filtros
    # que casar: el unico que queda es el de `inventario_vivo`.
    #
    # La regla se queda, y no se relaja a "1 o mas": si alguien vuelve a escribir
    # `cargar_cortes` de verdad, este numero tiene que subir a la vez y esta
    # cuenta es lo que obliga a mirarlo. Con `>= 1` pasaria una version a medias
    # sin decir nada, y el tablero ensenaria piezas que no estan.
    archivos = {
        'supabase_inventario_preventa.sql': 1,   # solo inventario_vivo
    }
    for nombre, esperados in archivos.items():
        sql = leer(nombre)
        if sql is None: continue
        n = sql.count(FILTRO)
        if n != esperados:
            falla('preventa-stock',
                  '%s tiene %d filtros de entrega de preventa y deberían ser %d. '
                  'inventario_vivo y cargar_cortes tienen que excluir lo MISMO, o el '
                  'tablero enseña stock que no existe.' % (nombre, n, esperados))


def versionados():
    """Los archivos que git conoce en esta carpeta.

    24-ago-2026: `r_cadenas` mira TODOS los .sql del directorio para saber que
    devuelve `login_asesor`. Un respaldo suelto —`_b.sql`, «copia de
    supabase_hoja_auth.sql»— aporta sus campos como si fuera el bueno, y la
    regla da por entregado algo que el archivo de verdad ya no devuelve.

    Se descubrio porque el respaldo lo dejaba la propia prueba de la regla: al
    quitarle un campo al login, seguia diciendo que todo estaba bien. Un archivo
    que nadie va a pegar en el servidor no puede contar como si lo fuera."""
    try:
        r = subprocess.run(['git', 'ls-files'], cwd=BASE, capture_output=True,
                           timeout=20, encoding='utf-8', errors='replace')
        if r.returncode != 0: return None      # sin git: no se filtra nada
        return set(x.strip() for x in (r.stdout or '').split('\n') if x.strip())
    except (OSError, subprocess.SubprocessError):
        return None


def por_publicar():
    """Lo versionado MAS lo que esta a punto de serlo.

    15-sep-2026: el concurso llego con seis archivos nuevos. El escaneo de
    privacidad solo miraba `versionados()` —lo que git YA rastrea— asi que los
    seis pasaron limpios sin haberse mirado, y uno traia el numero de empleado
    real de un asesor en el texto de prueba. El aviso habria llegado al commit
    siguiente, es decir, despues de publicarlo.

    `versionados()` no se amplia porque otras reglas dependen de que deje fuera
    los respaldos sueltos. Aqui hace falta lo contrario: un archivo sin `git
    add` es exactamente el que nadie ha revisado todavia."""
    base = versionados()
    if base is None: return None
    try:
        r = subprocess.run(['git', 'ls-files', '--others', '--exclude-standard'],
                           cwd=BASE, capture_output=True, timeout=20,
                           encoding='utf-8', errors='replace')
        if r.returncode == 0:
            base = base | set(x.strip() for x in (r.stdout or '').splitlines() if x.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return base



def git_cambiados(staged):
    cmd = ['git', 'diff', '--name-only'] + (['--cached'] if staged else ['HEAD'])
    try:
        r = subprocess.run(cmd, cwd=BASE, capture_output=True, text=True, timeout=20)
        return [os.path.basename(x) for x in r.stdout.split('\n') if x.strip()]
    except (OSError, subprocess.SubprocessError):
        return []


def r_git():
    """Cinco reglas le preguntan a git. Sin git, las cinco callan y esto dice
    «Todo en orden» sin haber corrido ninguna.

    28-ago-2026: pasó de verdad. Se tocó `admin.html` en una máquina sin git en
    el PATH; `git_cambiados` devolvió [] por su `except OSError`, `r_version` se
    salió por el `if not cambiados: return` y el verificador dio el visto bueno
    sin comprobar VERSION — que era exactamente lo que faltaba subir. Con ella
    callaron `r_contrato_sql`, `r_returns_table_drop` y `r_funcion_repetida`, y
    `git_publicados` dejó de filtrar los .sql que no están en el repo.

    Es el mismo fallo que este archivo ya describe dos veces con otra causa:
    «una regla que calla por no saber leer el archivo es peor que no tenerla,
    porque además da permiso». Aquí no sabe leer el repo.

    FALLA y no avisa. Un aviso al final de una lista de «ok» verdes no para a
    nadie, y lo que está en juego es subir sin VERSION: la página queda al día y
    los celulares del equipo se quedan con la copia vieja, sin error y sin
    aviso. Eso ya costó horas el 1-ago-2026."""
    try:
        r = subprocess.run(['git', 'rev-parse', '--git-dir'], cwd=BASE,
                           capture_output=True, timeout=20,
                           encoding='utf-8', errors='replace')
    except (OSError, subprocess.SubprocessError) as e:
        falla('git', 'no se pudo ejecutar git (%s). Lo consultan la VERSION del '
                     'service worker, el contrato SQL, el DROP del RETURNS TABLE '
                     'y las funciones repetidas: sin él se saltan todas en '
                     'silencio.' % (str(e)[:70] or 'no está en el PATH'))
        return
    if r.returncode != 0:
        falla('git', 'git no reconoce esto como repositorio (%s). Las reglas que '
                     'comparan contra el último commit no pueden correr, y sin '
                     'este aviso se saltarían sin decir nada.'
              % ((r.stderr or '').strip().replace('\n', ' ')[:70] or 'sin detalle'))


# ── 4 · Datos personales ────────────────────────────
# Esta regla YA NO VIVE AQUI. Vive en `../tablero-hes1217/verificar.py`, y este
# repo la corre desde `.githooks/pre-commit` con `--solo-datos .`.
#
# 15-sep-2026: aqui habia una copia, y llevaba semanas atrasada. No tenia
# `r_nombres_forma()` —la regla que NO necesita una lista de personas, o sea la
# unica que puede cubrir a los asesores de las demas tiendas, que se dan de alta
# desde la app y no estan en ningun archivo— ni la deduccion de nombres de pila.
#
# Dos copias de la misma regla quieren decir que la que se queda corta es
# siempre la que nadie esta mirando. Aqui era esta: el repo multi-tienda, el
# publico, el que usan los otros gerentes.
#
# La lista y el mapeo viven en el `_privado/` de la 1217, que es donde se
# mantienen de verdad. Si el hook no encuentra el repo hermano, PARA el commit:
# callar dejaria este repo sin nadie mirandolo y sin decirlo.

# ── 5 · Secretos ────────────────────────────────────────────
# 2-ago-2026: al respaldar el Apps Script se vio que configurarOneSignal() traía
# la App ID y la API key escritas en el código. Nunca llegó a este repo —que es
# público— porque el GAS no estaba versionado, pero al versionarlo habría
# entrado con todo y llave. De ahí los dos últimos patrones.
def r_secretos():
    patrones = [(r'sb_secret_[A-Za-z0-9_-]{8,}', 'llave secreta de Supabase'),
                (r'service_role', 'service_role'),
                (r'eyJ[A-Za-z0-9_-]{20,}\.eyJ[A-Za-z0-9_-]{20,}', 'JWT'),
                (r"GAS_TOKEN\s*=\s*['\"][A-Za-z0-9]{16,}", 'token escrito a mano'),
                (r'os_v2_app_[A-Za-z0-9]{16,}', 'API key de OneSignal'),
                (r"ONESIGNAL_(?:KEY|APP_ID)['\"]?\s*:\s*['\"][A-Za-z0-9-]{8,}",
                 'credencial de OneSignal escrita en el código')]
    for p in HTML + SUELTOS + ['sw.js', 'datos.js'] + GS:
        s = leer(p)
        if s is None: continue
        for rx, que in patrones:
            if re.search(rx, s):
                falla('secretos', '%s contiene %s' % (p, que))


# ── 6 · Errores que se tragan en silencio ───────────────────
# Todos los fallos de hoy tardaron horas en verse porque nadie los pintaba:
# el catch asumía "sin conexión" y la app seguía como si nada.
def r_silencios():
    """Un catch vacío solo se acepta con el motivo escrito.

    Los 26 que había se revisaron uno por uno el 2-ago-2026: 19 eran legítimos
    (cachés de localStorage, el beep de la captura) y llevan su comentario; los
    otros tapaban fallas reales y ahora avisan. La regla es que cualquiera nuevo
    tenga explicación al lado o arriba, para no volver a acumularlos sin querer.

    3-ago-2026: la regla tenía dos puntos ciegos y por eso decía "todo en orden"
    sin haber mirado de verdad.

      · Solo veía `catch(e){}` con las llaves en la MISMA línea. Uno escrito en
        varias líneas —que es como se escriben los que llevan algo dentro y
        luego se vacían— pasaba entero sin que nadie lo mirara.
      · Daba por justificado cualquier `//` en las cuatro líneas de arriba. Un
        `// ---- sección ----` que no habla del catch valía como explicación.
        Los 7 legítimos que dependen del comentario de arriba lo tienen en la
        línea inmediatamente anterior, así que estrecharlo a una no molesta a
        ninguno y cierra la puerta.
    """
    for p in HTML + SUELTOS:
        s = leer(p)
        if s is None: continue
        L = s.split('\n')
        sin_motivo = []
        for ini, fin in zonas_script(s):
            for m in re.finditer(r'catch\s*(?:\([^)]*\))?\s*\{', s[ini:fin]):
                abre = ini + m.end() - 1
                cuerpo, cierra = cierre_de_bloque(s, abre)
                # ¿queda algo si se le quitan los comentarios?
                vivo = re.sub(r'/\*.*?\*/', '',
                              re.sub(r'//[^\n]*', '', cuerpo), flags=re.S).strip()
                if vivo: continue                       # hace algo: no es un silencio
                if '//' in cuerpo or '/*' in cuerpo: continue   # explicado por dentro
                n = s[:abre].count('\n')                # 0-based, línea del ARCHIVO
                # explicación al lado: lo que sigue al } de cierre, misma línea
                al_lado = s[cierra + 1:].split('\n')[0]
                if '//' in al_lado: continue
                # o justo encima: la línea inmediatamente anterior, no cuatro
                if n > 0 and '//' in L[n - 1]: continue
                sin_motivo.append(n + 1)
        if sin_motivo:
            falla('silencio', '%s: catch vacío sin explicar en línea(s) %s. '
                              'Si callar es correcto, escribe por qué al lado o '
                              'en la línea de arriba; si no, que avise.'
                  % (p, ', '.join(map(str, sorted(sin_motivo)[:6]))))


# ── 7 · Cadenas que se rompen juntas ────────────────────────
# Ver MAPA.md. Cada una tumbó algo en producción el 1-ago-2026.
def r_cadenas():
    # 7a · La sesión se arma campo por campo: lo que devuelve login_asesor
    # tiene que estar nombrado en index.html o se pierde en silencio.
    idx = leer('index.html')
    if idx:
        # Hay DOS cfg (login por PIN y login por sesión de gerente) y los dos
        # tienen que llevar los mismos campos: se arman uno por uno, así que
        # basta olvidarlo en uno para que esa vía quede sin token.
        cfgs = re.findall(r'const cfg\s*=\s*\{[^}]*\}', idx)
        if len(cfgs) < 2:
            aviso('cadena', 'index.html: esperaba dos "const cfg"; revisa a mano '
                            'que ambos caminos de login guarden lo mismo')
        # `gas_url` ya no está en la lista: no hay Apps Script al que apuntar.
        # `gas_token` SÍ sigue, y no por herencia: es la credencial de escritura
        # de Supabase (`escritura_ok_`, 36 funciones). Sin ella en la sesión, la
        # tienda consulta bien y pierde en silencio todo lo que capture.
        for n, bloque in enumerate(cfgs, 1):
            for campo in ('store_id', 'gas_token', 'hoja_auth', 'vendedores'):
                if campo not in bloque:
                    falla('cadena', 'index.html: el cfg #%d no guarda "%s"; quien '
                                    'entre por ahí se queda sin él (MAPA cadena 1)'
                                    % (n, campo))
        m = re.search(r"const COLS\s*=\s*'([^']+)'", idx)
        if m and 'gas_token' not in m.group(1):
            falla('cadena', 'index.html: COLS no pide gas_token, el gerente entra sin token')

    # 7a-bis · Lo que el cliente lee de la sesión, el login lo tiene que dar.
    # 2-ago-2026: index.html leía data.hoja_auth y login_asesor no lo devolvía.
    # Quedaba '' y `currentVend === DESCARGA_AUTORIZADA` era falso siempre, así
    # que el botón de las ventas del día estuvo oculto para todos —incluida la
    # única persona que lo usa— sin que nada fallara a la vista. El 1-ago se
    # arregló el nombre del campo en el cliente y se dio por cerrado; el lado
    # del servidor nunca se tocó.
    if idx:
        m = re.search(r'const cfg\s*=\s*\{([^}]*)\}', idx)
        pedidos = set(re.findall(r'data\.(\w+)', m.group(1))) if m else set()
        entregados, hay_sql = set(), False
        vers = versionados()
        for d in (BASE, os.path.dirname(BASE)):
            try: archivos = [x for x in os.listdir(d) if x.endswith('.sql')]
            except OSError: continue
            # En la carpeta del repo, solo los que git conoce: un respaldo suelto
            # aportaria campos que el archivo de verdad ya no devuelve, y la
            # regla daria por bueno lo que viene a vigilar.
            if d == BASE and vers is not None:
                archivos = [x for x in archivos if x in vers]
            for f in archivos:
                try: s = io.open(os.path.join(d, f), encoding='utf-8').read()
                except OSError: continue
                for ret in re.findall(r'login_asesor\s*\([^)]*\)\s*\n?\s*RETURNS TABLE\s*\(((?:[^()]|\([^()]*\))*)\)',
                                      s, re.I):
                    hay_sql = True
                    entregados |= set(re.findall(r'(\w+)\s+(?:text|jsonb|boolean|int)', ret))
        faltan = pedidos - entregados - {'vendedores'}
        if hay_sql and faltan:
            falla('cadena', 'index.html lee de la sesión %s, y login_asesor no lo(s) '
                            'devuelve en ningún .sql. Llega vacío y quien dependa de '
                            'eso se queda sin ver nada (MAPA cadena 1)'
                  % ', '.join('"%s"' % x for x in sorted(faltan)))

    # 7b · El precio que se cobra y el que se muestra usan la misma prioridad.
    cap, tab = leer('captura_series.html'), leer('tablero.html')
    if cap and 'promoActiva' in cap and 'if(!pr.d2) return null;' not in cap:
        falla('cadena', 'captura_series: promoActiva ya no exige fecha de fin; '
                        'volvería a cobrar promociones vencidas (MAPA cadena 3)')
    if tab and 'const vigenteHoy' in tab and '!!x.d2' not in tab:
        falla('cadena', 'tablero: vigenteHoy ya no exige fecha de fin (MAPA cadena 3)')

    # 7b-bis · La fecha que manda la app y la que compara el GAS son la misma.
    # La hoja guarda "2/8/2026" sin ceros a la izquierda, y leerVentasDetalle_
    # compara ese texto letra por letra. Si alguien "arregla" fechaGas con
    # padStart para que se vea 02/08/2026, deja de encontrar y no falla: devuelve
    # lista vacía, que en pantalla parece "no hubo ventas ese día".
    if cap and 'fechaGas' in cap:
        m = re.search(r'const fechaGas\s*=\s*([^;]+);', cap)
        if m and ('padStart' in m.group(1) or 'toISOString' in m.group(1)):
            falla('cadena', 'captura_series: fechaGas está rellenando con ceros o '
                            'usando ISO. La hoja guarda "2/8/2026" y el Apps Script '
                            'compara ese texto: no encontraría nada y se vería como '
                            '"sin ventas" (MAPA cadena 3)')
        gs = leer('GAS_Codigo.gs')
        if gs and m:
            # ambos lados tienen que construirla igual: getDate()/getMonth()+1/getFullYear()
            patron = r"getDate\(\)\s*\+\s*'/'\s*\+\s*\(\s*\w+\.getMonth\(\)\s*\+\s*1\s*\)\s*\+\s*'/'"
            if re.search(patron, gs) and not re.search(patron, m.group(1)):
                falla('cadena', 'captura_series: fechaGas ya no arma la fecha como '
                                'fmtFecha_ del Apps Script; dejarían de coincidir')

    # 7c · Escanear y teclear deben llenar igual.
    if cap and 'CAT_POR_SKU' in cap:
        if cap.count('aplicarProducto(') < 3:
            falla('cadena', 'captura_series: escanear y teclear ya no comparten '
                            'aplicarProducto; van a divergir (MAPA cadena 4)')

    # 7d · La fórmula del stock. Se verificó en piso: On Hand NO incluye exhibición.
    if tab and re.search(r'item\.stock\s*=\s*Math\.max\(0,\s*o\s*-\s*e\b', tab):
        falla('cadena', 'tablero: finalizarStock está restando la exhibición del '
                        'On Hand. Se comprobó en piso que NO se solapan: mostraría '
                        'menos stock del real (MAPA cadena 5)')


# ── 15 · El precache tiene que bajar de la red ──────────────
# 9-ago-2026. `c.add(url)` a secas pasa por la cache HTTP del navegador, y
# GitHub Pages manda max-age=600: la cache nueva se llenaba con los HTML
# VIEJOS que el navegador ya tenia. El service worker los servia creyendo que
# eran los ultimos, y como la cache lleva el numero de version correcto no
# habia forma de verlo desde fuera. El equipo estuvo dos dias sin recibir un
# solo arreglo por esto.
def r_precache():
    s = leer('sw.js')
    if s is None:
        falla('precache', 'no encuentro sw.js'); return
    m = re.search(r'addEventListener\(\s*.install.', s)
    if not m:
        falla('precache', 'sw.js no tiene el evento install'); return
    cuerpo = s[m.start():m.start() + 1600]
    # Sin comentarios: el propio comentario que explica esto dice "reload" y
    # satisfacia la regla aunque el codigo ya no lo hiciera. Una regla que se
    # cumple sola con su documentacion no vigila nada.
    codigo = re.sub(r'/\*.*?\*/', '', cuerpo, flags=re.S)
    codigo = re.sub(r'//[^\n]*', '', codigo)
    if re.search(r'cache\s*:\s*.reload.', codigo):
        return
    falla('precache', "sw.js precachea sin cache:'reload': se guardaran los "
                      'archivos que el navegador tenga en su cache HTTP, no los '
                      'publicados, y la app servira una version vieja sin avisar')


# ── 13-ter · Paleta: se puede limpiar, no ensuciar ──────────
# 22-sep-2026, con el rediseño visual. Ninguna página compartía estilo: Captura
# usaba 84 colores distintos y el tablero 72, casi todos puestos a mano una vez
# y nunca más. Así, cada pantalla parecía de otra app.
#
# Limpiarlo es trabajo de varias sesiones (ver estilo.css). Esta regla es el
# TRINQUETE: el número de colores de cada página puede bajar, nunca subir. Un
# color nuevo se agrega como variable en estilo.css y se usa por su nombre
# (var(--alerta)), no como #b01c22 suelto en un archivo.
#
# Cuando una página baja, se baja aquí su tope en el mismo commit — el aviso lo
# dice — para que no quede holgura que otro se gaste.
#
# Los topes son los de ESTA copia (26-sep-2026, al traer la regla de la 1217),
# contados sobre sus páginas: no los de allá, que tenían Mr Fix y el concurso.
PALETA_TOPE = {
    'index.html': 2, 'tablero.html': 4, 'captura_series.html': 12,
    'admin.html': 6, 'horarios.html': 3, 'comisiones.html': 1,
    'estilo.css': 19,
}
def _colores(texto):
    return set(c.lower() for c in re.findall(r'#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b', texto))

# Páginas que ya van ENTERAS con la escala de letra de estilo.css (--t-*): ahí
# un `font-size:12px` suelto es una falla, no una holgura. El tablero llegó el
# 22-sep-2026 (v280) desde 29 tamaños distintos; su única excepción, el % del
# Assurant, es un token (--t-kpi), no un número a mano.
ESCALA_COMPLETA = ('tablero.html',)

def r_paleta():
    sw = leer('sw.js') or ''
    for arch, tope in PALETA_TOPE.items():
        s = leer(arch)
        if s is None:
            continue
        n = len(_colores(s))
        if n > tope:
            nuevos = ''
            try:
                antes = subprocess.run(['git', 'show', 'HEAD:' + arch], cwd=BASE,
                                       capture_output=True, text=True, encoding='utf-8',
                                       errors='replace').stdout
                nuevos = ', '.join(sorted(_colores(s) - _colores(antes))[:6])
            except (OSError, subprocess.SubprocessError):
                pass
            falla('paleta', '%s usa %d colores y su tope es %d%s. Usa una variable de '
                            'estilo.css (var(--alerta), var(--tinta-3)…) en vez de un '
                            'color suelto' % (arch, n, tope, (' — nuevos: ' + nuevos) if nuevos else ''))
        elif n < tope:
            aviso('paleta', '%s bajó a %d colores (tope %d): baja su tope en PALETA_TOPE '
                            'para que no quede holgura' % (arch, n, tope))
    for arch in ESCALA_COMPLETA:
        sueltos = sorted(set(re.findall(r'font-size\s*:\s*[0-9.]+(?:px|rem|em|pt)\b', leer(arch) or '')))
        if sueltos:
            falla('paleta', '%s tiene tamaños de letra fuera de la escala (%s). Usa '
                            'var(--t-xs) … var(--t-2xl) de estilo.css'
                            % (arch, ', '.join(sueltos[:5])))
        # El naranja de marca como LETRA da 2.9:1 sobre blanco: el ámbar que se
        # lee es --atencion. Incluye el semáforo del Assurant (15-25 %), que se
        # arma en JS como 'var(--…)'. Como borde o relleno, el naranja sí va.
        s = leer(arch) or ''
        naranja = re.findall(r"(?:(?<![a-z-])color\s*:\s*var\(--naranja\)|'var\(--naranja\)')", s)
        if naranja:
            falla('paleta', '%s usa el naranja de marca como color de texto (%d vez/veces): '
                            'no se lee (2.9:1). Usa var(--atencion)' % (arch, len(naranja)))
    # La página que se apoya en estilo.css sin tenerlo en caché abre SIN
    # encabezado ni colores cuando no hay señal, y con red se ve perfecta.
    for pagina in PALETA_TOPE:
        s = leer(pagina) or ''
        if re.search(r'<link[^>]+href="\./estilo\.css"', s) and "'./estilo.css'" not in sw:
            falla('paleta', '%s carga estilo.css pero no está en ARCHIVOS de sw.js: '
                            'sin señal la página abre sin estilo' % pagina)


# ── 13-bis · Los .js que carga cada página existen y se precachean ──────
# 20-ago-2026, al sacar `accClave`/`accPrefijo` de captura_series.html a
# `acc_codigos.js` para que Admin usara LA MISMA regla y no una copia.
#
# Compartir código entre páginas crea una dependencia que antes no había, y
# falla de la peor manera: el <script src> que no llega no rompe la página al
# abrirla —rompe la primera función que use lo que traía—. Aquí sería al
# teclear un código de artículo, con un ReferenceError que solo se ve en la
# consola del teléfono.
#
# Y si el archivo existe pero no está en ARCHIVOS del service worker, funciona
# con red y falla sin ella: el peor de los dos mundos, porque pasa las pruebas.
def r_scripts_locales():
    sw = leer('sw.js') or ''
    for pagina in ('index.html', 'tablero.html', 'captura_series.html',
                   'admin.html', 'comisiones.html', 'horarios.html'):
        s = leer(pagina)
        if s is None:
            continue
        for src in re.findall(r'<script[^>]+src="\./([^"]+\.js)"', s):
            if not os.path.exists(os.path.join(BASE, src)):
                falla('scripts', '%s carga ./%s y ese archivo no existe: la '
                                 'pagina abre igual y revienta al usar lo que '
                                 'traia' % (pagina, src))
                continue
            if ("'./%s'" % src) not in sw and ('"./%s"' % src) not in sw:
                falla('scripts', './%s lo carga %s pero no esta en ARCHIVOS de '
                                 'sw.js: funciona con red y falla sin ella'
                                 % (src, pagina))


# ── 14 · Que la app FUNCIONE, no solo que compile ───────────
# Las reglas de arriba leen el código. Éstas lo ejecutan: pintan las seis
# pantallas del tablero con una tienda inventada y recorren las 64 formas de
# salir de una pantalla y volver.
#
# Se añadieron el 8-ago-2026 después de publicar tres versiones seguidas con
# fallos que ninguna revisión de código habría visto —dos dejaron la app sin
# forma de llegar al menú— porque cada arreglo se probó por su camino y los
# fallos vivían en los cruces. Tardan menos de dos segundos las dos.
def r_pruebas():
    node = None
    for cand in ('node', 'node.exe'):
        try:
            subprocess.run([cand, '--version'], capture_output=True, timeout=10)
            node = cand; break
        except (OSError, subprocess.SubprocessError):
            pass
    if not node:
        aviso('pruebas', 'node no está instalado: no se pudo ejecutar la app')
        return
    # Bibliotecas, no pruebas: no se ejecutan solas.
    APOYO = ('dom.js', 'entorno.js', 'casos_tablero.js')
    GUIONES = ('humo_tablero.js', 'humo_captura.js', 'humo_menu.js',
               'login_a_captura.js', 'navegacion.js', 'actualizacion.js',
               'cola_ventas.js', 'cea_vigencia.js', 'cea_precio_nuevo.js',
               'comisiones_privadas.js', 'registro_invitacion.js',
               'ventas_dia_seguro.js', 'lector_etiqueta.js',
               'venta_borrar.js', 'venta_quien.js', 'pantalla_390.js',
               'nombres_cliente.js', 'captura_nombres_seguro.js',
               'horario_hoy.js', 'horario_cambio_anio.js', 'horario_sesion_ajena.js', 'equipo_bajas.js', 'cea_precio_lista.js',
               'cea_varias_vigencias.js', 'cea_anio_inicio.js', 'cea_revision.js', 'cea_varias_promos.js', 'cea_muestras_verdes.js',
               'recarga_en_su_sitio.js', 'candado_token.js', 'login_limite.js', 'cambio_clave.js',
               'eol_cache.js', 'captura_promos_vacias.js', 'captura_foto_serie.js',
               'captura_apartado_y_precio.js', 'horario_silla_comida.js')

    # La lista de arriba es explícita a propósito —así falta un archivo y se
    # nota—, pero eso deja el hueco contrario: una prueba escrita y no añadida
    # aquí no corre nunca, y nada lo dice. Se pasa por escrito y no se usa.
    try:
        sueltas = [f for f in sorted(os.listdir(os.path.join(BASE, 'pruebas')))
                   if f.endswith('.js') and f not in GUIONES and f not in APOYO]
    except OSError:
        sueltas = []
    for f in sueltas:
        falla('pruebas', 'pruebas/%s existe pero no está en la lista de '
                         'verificar.py: no se ejecuta, y parece que sí' % f)

    for guion in GUIONES:
        ruta = os.path.join(BASE, 'pruebas', guion)
        if not os.path.exists(ruta):
            falla('pruebas', 'falta pruebas/%s — es lo que impide publicar una app '
                             'que no se puede usar' % guion)
            continue
        try:
            r = subprocess.run([node, ruta], capture_output=True, text=True,
                               timeout=120, encoding='utf-8', errors='replace')
        except subprocess.SubprocessError as e:
            falla('pruebas', '%s no pudo correr: %s' % (guion, e))
            continue
        salida = (r.stdout or '').strip() + (('\n' + r.stderr.strip()) if r.returncode and r.stderr else '')
        if r.returncode:
            for linea in salida.splitlines()[:12]:
                falla('pruebas', linea.strip())
        elif salida:
            print('  ok     %s' % salida.splitlines()[0])


# ── 16 · Una función que ESCRIBE no puede ir marcada STABLE ──
def _sql_sin_comentarios(t):
    if not t: return ''   # `git show` de un archivo que no estaba devuelve vacio
    # Los de bloque TAMBIEN: un comentario que explica por que un alias no debe
    # llamarse `r` contiene, por fuerza, el texto del alias malo. Sin quitarlos,
    # la regla se denuncia a si misma y el aviso real se pierde entre los falsos.
    t = re.sub(r'/\*.*?\*/', '', t, flags=re.S)
    return re.sub(r'--[^\n]*', '', t)


def r_sql_volatilidad():
    """Marcar STABLE algo que escribe da un 405, y la app lo llama «sin conexión».

    20-ago-2026: `accesorios_tecnico_lista` y `accesorios_tecnico_foto` iban
    marcadas STABLE y llamaban a `tecnico_ok_`, que sella `ultimo_acceso` con un
    UPDATE. PostgREST corre las funciones STABLE en transacción de SOLO LECTURA,
    así que reventaban con `25006: cannot execute UPDATE in a read-only
    transaction`.

    Lo que lo hizo caro fue CUÁNDO falla: solo con la clave BUENA. Con una mala,
    `tecnico_ok_` sale en el SELECT, antes del UPDATE, y devuelve cero filas tan
    tranquila. O sea que probarlo con una clave inventada —lo primero que hace
    cualquiera— sale bien, y el único que ve el fallo es el técnico de verdad.

    Se mira también a QUIÉN llama cada función, no solo su cuerpo: aquí ninguna
    de las dos tenía un UPDATE a la vista. El UPDATE estaba una llamada más
    abajo, y esa es justo la razón de que se marcaran STABLE sin que chirriara."""
    # El nombre de la tabla al final y NO un \b: `UPDATE\s+\w\b` no casa nunca
    # —la \w se come la primera letra y entre esa y la segunda no hay límite—,
    # y así la regla daba por buenas justo las funciones que venía a cazar.
    # Pedir el identificador de después deja fuera el `FOR UPDATE` de un SELECT,
    # que es un bloqueo de fila y no una escritura.
    ESCRIBE = re.compile(r'\b(?:INSERT\s+INTO|DELETE\s+FROM|UPDATE)\s+[\w"]', re.I)
    funcs = {}
    for ruta in sorted(glob.glob(os.path.join(BASE, 'supabase_*.sql'))):
        arch = os.path.basename(ruta)
        s = leer(arch)
        if s is None: continue
        for m in re.finditer(r'CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+public\.(\w+)\s*\(',
                             s, re.I):
            cab = re.search(r'\bAS\s+(\$\w*\$)', s[m.end():], re.I)
            if not cab: continue
            tag = cab.group(1)
            ini = m.end() + cab.end()
            fin = s.find(tag, ini)
            if fin < 0: continue
            # Sin comentarios: la explicación de POR QUÉ una función no es STABLE
            # lleva la palabra STABLE escrita, y la regla se delataría sola.
            fija = re.search(r'\b(STABLE|IMMUTABLE)\b',
                             _sql_sin_comentarios(s[m.end(): m.end() + cab.start()]), re.I)
            funcs[m.group(1)] = (arch, fija.group(1).upper() if fija else '',
                                 _sql_sin_comentarios(s[ini:fin]))

    escriben = set(n for n, (_, _, c) in funcs.items() if ESCRIBE.search(c))
    for _ in range(len(funcs) + 1):          # y quien las llama, y quien llama a esas
        nuevas = set()
        for n, (_, _, c) in funcs.items():
            if n in escriben: continue
            for otra in escriben:
                if re.search(r'\b%s\s*\(' % re.escape(otra), c):
                    nuevas.add(n); break
        if not nuevas: break
        escriben |= nuevas

    for n in sorted(escriben):
        arch, fija, _ = funcs[n]
        if fija:
            falla('sql-volatil',
                  '%s: `%s` va marcada %s y escribe (o llama a algo que escribe). '
                  'PostgREST la corre en transacción de solo lectura y devuelve 405; '
                  'la pantalla lo enseña como «no hay conexión». Quítale %s.'
                  % (arch, n, fija, fija))


# ── 17 · Un botón de galería que abre la cámara ─────────────
def r_galeria():
    """`capture` en el input de la galería la anula, y no se ve por ningún lado.

    24-ago-2026: el ticket del accesorio solo se podía fotografiar en el momento
    —`capture="environment"` ABRE LA CÁMARA y deja fuera el carrete—, así que un
    ticket ya guardado en el teléfono no había forma de subirlo.

    El fallo que vigila esta regla es el de después: copiar el input de la cámara
    para hacer el de la galería y dejarle el `capture` puesto. El botón aparece,
    se pulsa, se abre la cámara y el asesor supone que el teléfono es así. No hay
    error, no hay pantalla en blanco: hay una función que dice estar y no está."""
    for p in HTML + SUELTOS:
        s = leer(p)
        if s is None: continue
        for m in re.finditer(r'<input[^>]*type="file"[^>]*>', s, re.I):
            tag = m.group(0)
            idm = re.search(r'id="([^"]+)"', tag)
            if not idm or 'image/' not in tag: continue
            if re.search(r'gal', idm.group(1), re.I) and 'capture' in tag.lower():
                falla('galeria',
                      '%s: el input `%s` es el de la galería y lleva `capture`, '
                      'que abre la cámara. El botón estaría ahí sin hacer lo suyo, '
                      'y eso no da error en ningún sitio.' % (p, idm.group(1)))


# ── 19 · Un alias de tabla que pisa una variable del DECLARE ─
def r_alias_variable():
    """plpgsql resuelve sus variables ANTES que las tablas, y revienta entera.

    24-ago-2026: al ampliar `accesorios_tecnico_foto` para aceptar reparaciones
    se escribió `FROM public.reparaciones r`, en una función que declara
    `r record`. El `r.store_id` del WHERE se leyó como un campo de la variable
    —sin asignar todavía— y la función murió con
    `55000: record "r" is not assigned yet`.

    Lo que lo hace caro es el alcance: no falla solo lo nuevo. Esa función es la
    que abre TODAS las fotos, así que un alias de dos letras dejó al técnico sin
    poder ver tampoco los tickets de accesorios, que llevaban semanas
    funcionando. Y la variable se declara en un archivo distinto del que se está
    editando, así que al escribir el alias no hay nada a la vista que chirríe.

    Se vio probando la función contra el servidor después de pegarla, no
    leyéndola: el SQL es válido y el fallo solo existe en tiempo de ejecución."""
    CLAVES = set('''where on group order limit having left right inner outer full
                    join cross union all as into using set returning for loop
                    and or not exists select from natural lateral'''.split())
    for ruta in sorted(glob.glob(os.path.join(BASE, 'supabase_*.sql'))):
        arch = os.path.basename(ruta)
        s = leer(arch)
        if s is None: continue
        for m in re.finditer(r'CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+public\.(\w+)\s*\(',
                             s, re.I):
            cab = re.search(r'\bAS\s+(\$\w*\$)', s[m.end():], re.I)
            if not cab: continue
            tag = cab.group(1)
            ini = m.end() + cab.end()
            fin = s.find(tag, ini)
            if fin < 0: continue
            cuerpo = _sql_sin_comentarios(s[ini:fin])

            # Las variables del DECLARE (lo que va entre DECLARE y el BEGIN)
            dec = re.search(r'\bDECLARE\b(.*?)\bBEGIN\b', cuerpo, re.I | re.S)
            if not dec: continue
            # Solo las de tipo RECORD (o %ROWTYPE). Con una variable escalar no
            # hay choque: un `int` no tiene campos, asi que `a.venta_id` resuelve
            # a la tabla y funciona. `cargar_cortes` lleva meses cargando el
            # inventario cada dia con un alias `a` y una variable `a int`.
            # Marcarlas seria enseñar cinco fallos falsos, y una regla que grita
            # sin motivo se acaba desactivando entera —con el fallo de verdad
            # dentro—.
            variables = set()
            for linea in dec.group(1).split(';'):
                v = re.match(r'\s*(\w+)\s+(record\b|\w+%rowtype\b)', linea, re.I)
                if v: variables.add(v.group(1).lower())
            if not variables: continue

            # Los alias de tabla del cuerpo
            for a in re.finditer(r'\b(?:FROM|JOIN)\s+(?:public\.)?\w+\s+(?:AS\s+)?(\w+)',
                                 cuerpo, re.I):
                alias = a.group(1).lower()
                if alias in CLAVES or alias not in variables: continue
                falla('alias-var',
                      '%s: `%s` usa `%s` como alias de tabla y `%s` es tambien una '
                      'variable del DECLARE. plpgsql resuelve la variable primero, asi '
                      'que la funcion entera falla en ejecucion (55000) aunque el SQL '
                      'sea valido. Cambiale el alias.' % (arch, m.group(1), alias, alias))


# ── 20 · Cambiar el RETURNS TABLE exige DROP antes ───────────
def _cols_returns_table(texto):
    r"""{funcion: [columnas]} de cada RETURNS TABLE del archivo.

    Se parte por comas de NIVEL SUPERIOR y se toma el primer identificador de
    cada trozo. La version anterior usaba `^\s*(\w+)\s+\w`, que coge solo el
    primero de cada LINEA: con `dia integer, ticket text` en un renglon veia
    `dia` y se perdia `ticket`. Para el aviso de `r_contrato_sql` da igual
    —enseña una muestra—, pero aqui se comparan dos listas, y una columna
    añadida al final de una linea que ya existia no cambiaba nada. La regla
    decia que todo estaba bien justo en el caso que venia a cazar.

    Los parentesis se respetan porque `numeric(12,2)` lleva su propia coma."""
    fuera = {}
    for m in re.finditer(r'FUNCTION\s+public\.(\w+)\s*\([^)]*\)\s*\n?\s*RETURNS\s+TABLE\s*\(([^;]*?)\)\s*\n\s*(?:--[^\n]*\n\s*)*LANGUAGE',
                         _sql_sin_comentarios(texto), re.I):
        cols, trozo, hondo = [], '', 0
        for ch in m.group(2):
            if ch == '(': hondo += 1
            elif ch == ')': hondo -= 1
            if ch == ',' and hondo == 0:
                cols.append(trozo); trozo = ''
            else:
                trozo += ch
        cols.append(trozo)
        nombres = []
        for c in cols:
            n = re.match(r'\s*(\w+)\s+\w', c)
            if n: nombres.append(n.group(1).lower())
        fuera[m.group(1)] = nombres
    return fuera


def r_returns_table_drop():
    """`CREATE OR REPLACE` no puede cambiar el tipo de retorno. Da 42P13 al pegar.

    24-ago-2026: a `accesorios_reporte` se le añadieron `captura_id` y
    `tiene_foto` para poder abrir el ticket desde el reporte. El archivo pasó
    todas las reglas, se dio por bueno y el error salió **en el SQL Editor**, con
    el pegado a medias:

        42P13: cannot change return type of existing function

    Es de los pocos fallos que no se pueden ver leyendo el archivo, porque
    dependen de lo que YA hay en el servidor. Pero sí se puede ver que el
    RETURNS TABLE cambió respecto al último commit, y eso basta: si cambió, hace
    falta un `DROP FUNCTION` delante.

    ⚠️ `git show` va con `encoding='utf-8'` EXPLÍCITO. Con `text=True` a secas,
    en Windows decodifica en cp1252, revienta con el primer acento del archivo y
    deja `stdout` vacío: la regla comparaba contra nada, no encontraba ningún
    cambio y decía que todo estaba bien. Una regla que calla por no saber leer el
    archivo es peor que no tenerla, porque además da permiso.

    ⚠️ El `DROP` se lleva los GRANT por delante. Por eso la regla exige también
    que el archivo vuelva a dar permisos: una función sin `GRANT` existe pero no
    la puede llamar nadie, y la pantalla dice «sin permiso» con todo bien puesto
    —que es exactamente el fallo de v199, tres días antes—."""
    staged = '--staged' in sys.argv
    for arch in [c for c in git_cambiados(staged) if c.endswith('.sql')]:
        ahora = leer(arch)
        if ahora is None: continue
        try:
            ref = 'HEAD:./' + arch
            r = subprocess.run(['git', 'show', ref], cwd=BASE,
                               capture_output=True, timeout=20,
                               encoding='utf-8', errors='replace')
            if r.returncode != 0: continue      # archivo nuevo: nada que romper
            antes = r.stdout or ''
        except (OSError, subprocess.SubprocessError):
            continue

        viejas, nuevas = _cols_returns_table(antes), _cols_returns_table(ahora)
        for fn, cols in nuevas.items():
            if fn not in viejas or viejas[fn] == cols: continue
            if not re.search(r'DROP\s+FUNCTION\s+(?:IF\s+EXISTS\s+)?public\.%s\b' % re.escape(fn),
                             ahora, re.I):
                falla('drop-returns',
                      '%s: `%s` cambia sus columnas (%s -> %s) y no lleva un '
                      'DROP FUNCTION delante. Al pegarlo saldra 42P13 y el archivo '
                      'se quedara a medias.'
                      % (arch, fn, ', '.join(viejas[fn]) or 'ninguna',
                         ', '.join(cols) or 'ninguna'))
            elif not re.search(r'GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+public\.%s\b' % re.escape(fn),
                               ahora, re.I):
                falla('drop-returns',
                      '%s: `%s` se DROPea pero el archivo no le vuelve a dar GRANT. '
                      'Quedaria existiendo y sin que nadie pueda llamarla, y la '
                      'pantalla lo ensena como falta de permiso.' % (arch, fn))


# ── 21 · La misma funcion definida en dos archivos ──────────
def r_funcion_repetida():
    """Gana la ultima que se pegue, y repegar un archivo viejo revierte en silencio.

    24-ago-2026: `accesorios_tecnico_foto` estaba definida en
    `supabase_tecnicos.sql` —solo accesorios— y otra vez en
    `supabase_reparaciones.sql`, ampliada para servir tambien los tickets de
    reparacion. Repegar el primero por cualquier motivo ajeno —dar de alta un
    tecnico, cambiar una clave— habria devuelto la version vieja y roto las
    fotos de las reparaciones, sin tocar nada relacionado y sin dar error.

    Es AVISO y no falla porque en este repo redefinir una funcion en un archivo
    posterior es el mecanismo de migracion: `ventas_detalle`, `inventario_vivo`
    y `apartados_lista` viven asi desde hace meses y funcionan. Bloquear el
    commit obligaria a limpiar todo eso de golpe.

    Solo habla de los archivos que se estan tocando en ESTE commit, que es
    cuando la pregunta sale barata: si vas a pegar este archivo, mira si te
    llevas por delante una version mas nueva de otro."""
    tocados = set(c for c in git_cambiados('--staged' in sys.argv) if c.endswith('.sql'))
    if not tocados: return

    donde = {}
    for ruta in sorted(glob.glob(os.path.join(BASE, 'supabase_*.sql'))):
        arch = os.path.basename(ruta)
        # supabase_TODO.sql es la CONCATENACION de los demas, no una fuente: si
        # se mirara, cada funcion apareceria dos veces —en su archivo y en el
        # junto— y esta regla senalaria las 80 como duplicadas. Ochenta avisos
        # falsos tapan los catorce de verdad, que es lo mismo que no tenerla.
        if arch == 'supabase_TODO.sql': continue
        s = leer(arch)
        if s is None: continue
        for m in re.finditer(r'CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+public\.(\w+)\s*\(',
                             _sql_sin_comentarios(s), re.I):
            donde.setdefault(m.group(1), []).append(arch)

    # Las que ya estan resueltas: `armar_sql.py` sabe cual tiene que ganar y se
    # niega a generar el SQL si el orden no lo cumple. Avisar de esas convertia
    # la regla en nueve lineas fijas en cada commit, y un aviso que sale siempre
    # se deja de leer — con el de verdad dentro.
    try:
        import armar_sql
        resueltas = armar_sql.ESPERADO_GANA
    except Exception:
        # Sin el script no se calla nada: no saber cual gana es peor que el ruido.
        resueltas = {}

    # Esto se mira SIEMPRE, tocara quien tocara: que `ESPERADO_GANA` siga
    # apuntando a un archivo que de verdad define esa funcion. Si se comprobara
    # solo al tocar ese archivo, el caso que se escapa es justo el peligroso —
    # alguien renombra o parte otro `.sql`, la definicion se muda, y el orden
    # queda apuntando a una version que ya no esta ahi.
    for fn, arch_bueno in sorted(resueltas.items()):
        if fn not in donde:
            falla('duplicada',
                  'armar_sql.py espera que `%s` gane en %s, y esa funcion ya no '
                  'se define en ningun .sql. Quitala de ESPERADO_GANA.'
                  % (fn, arch_bueno))
        elif arch_bueno not in set(donde[fn]):
            falla('duplicada',
                  '`%s` ya no se define en %s, que es donde armar_sql.py espera '
                  'que gane (esta en: %s). Actualiza ESPERADO_GANA, o el orden '
                  'deja ganando otra version sin decir nada.'
                  % (fn, arch_bueno, ', '.join(sorted(set(donde[fn])))))

    for fn, archivos in sorted(donde.items()):
        otros = sorted(set(archivos))
        if len(otros) < 2: continue
        if fn in resueltas: continue
        if not (tocados & set(otros)): continue
        aviso('duplicada',
              '`%s` se define en %d archivos: %s. Al pegar gana el ultimo, y '
              'repegar el viejo revierte al otro sin dar error. Anotala en '
              'ESPERADO_GANA de armar_sql.py con la version buena.'
              % (fn, len(otros), ', '.join(otros)))


def r_argumentos_cruzados():
    """Un argumento que encaja con OTRO parámetro de la misma función.

    2-sep-2026: `equipo_lista` llamaba a `public.puede_admin(p_quien, p_store)`,
    y la firma real es `puede_admin(p_store_id, p_empno)` — la tienda primero.
    Llamarla al revés NO da error: los dos parámetros son `text`, así que
    Postgres la acepta, compara el número de empleado contra `store_id`, no
    encuentra nada y devuelve **false**. El permiso se niega en silencio y la
    pantalla enseña una lista vacía, que se lee como «no hay nadie dado de
    alta». Media hora buscándolo en el sitio equivocado.

    Ayudó a equivocarse el mensaje de PostgREST, que al no encontrar una función
    lista los parámetros en orden ALFABÉTICO —«p_empno, p_store_id»— y se lee
    como si ese fuera el orden de la firma.

    La señal es barata y no necesita entender SQL: si el argumento de la
    posición 1 se parece al nombre del parámetro 2 (o al revés), están
    cruzados. `escritura_ok_(p_store, p_token)` contra `(p_store, p_token)`
    encaja en su sitio y no dice nada."""
    try:
        import armar_sql
        fuentes = armar_sql.LISTA
    except Exception:
        return
    s = '\n'.join(_sql_sin_comentarios(leer(p) or '') for p in fuentes)

    firmas = {}
    for m in re.finditer(r'create\s+(?:or\s+replace\s+)?function\s+(?:public\.)?(\w+)\s*\((.*?)\)\s*returns',
                         s, re.I | re.S):
        params = []
        for trozo in m.group(2).split(','):
            t = trozo.strip().split()
            if t and re.match(r'^\w+$', t[0]):
                params.append(t[0].lower())
        if params:
            firmas[m.group(1).lower()] = params

    def raiz(n):
        return re.sub(r'^p_', '', n.lower())

    for fn, params in sorted(firmas.items()):
        if len(params) < 2: continue
        for m in re.finditer(r'\bpublic\.%s\s*\(([^();]*)\)' % re.escape(fn), s, re.I):
            args = [a.strip().lower() for a in m.group(1).split(',')]
            if len(args) != len(params): continue
            if '=>' in m.group(1): continue          # por nombre: el orden da igual
            if not all(re.match(r'^\w+$', a) for a in args): continue
            for i, a in enumerate(args):
                ra = raiz(a)
                if not ra or len(ra) < 3: continue
                aqui = raiz(params[i])
                encaja_aqui = ra in aqui or aqui in ra
                otro = [j for j, p in enumerate(params)
                        if j != i and (ra in raiz(p) or raiz(p) in ra)]
                if not encaja_aqui and otro:
                    falla('argumentos',
                          'se llama a `%s(%s)` y su firma es `(%s)`: `%s` va en la '
                          'posición %d y encaja con el parámetro %d. Si los dos son '
                          'del mismo tipo, Postgres lo acepta y la función devuelve '
                          'lo que no es, sin dar error. Pásalos por nombre: '
                          '`%s => …`.'
                          % (fn, ', '.join(args), ', '.join(params), a, i + 1,
                             otro[0] + 1, params[otro[0]]))
                    break


def r_escritura_con_token():
    """Lo que escribe y se puede llamar desde el navegador tiene que pedir token.

    1-sep-2026: `venta_guardar` era la ÚNICA escritura sin candado. Es
    `SECURITY DEFINER` y aceptaba cualquier `store_id`, así que con la clave
    publicable —que va escrita en el HTML, que es público— se podían insertar
    ventas en la tienda de al lado: descontarle stock y acreditarle comisiones a
    quien fuera. Las otras 14 pasaban por `escritura_ok_` desde el 4-ago.

    No lo pilló ninguna regla; salió probando la API a mano contra la base
    recién montada.

    Mira la ÚLTIMA definición de cada función, que es la que gana al pegar.
    Importa: de `venta_guardar` hay CUATRO en el archivo y las tres primeras
    siguen sin candado —son su historia, y ahí no molestan—. Lo que no puede
    pasar es que gane una de ésas.

    Se salta lo que se defiende de otra forma: `auth.uid()` (sesión de gerente),
    `puede_admin`, o una comprobación propia de clave."""
    try:
        import armar_sql
        fuentes = armar_sql.LISTA
    except Exception:
        aviso('escritura', 'sin el orden de armar_sql.py no se puede saber qué '
                           'versión de cada función gana; no se comprobó el token.')
        return

    s = '\n'.join(_sql_sin_comentarios(leer(p) or '') for p in fuentes)
    con_grant = set(m.group(1).lower() for m in re.finditer(
        r'grant\s+execute\s+on\s+function\s+(?:public\.)?(\w+)', s, re.I))

    ultima = {}
    for m in re.finditer(r'create\s+(?:or\s+replace\s+)?function\s+(?:public\.)?(\w+)\s*\('
                         r'(.*?)\)\s*returns(.*?)\$(\w*)\$(.*?)\$\4\$', s, re.I | re.S):
        ultima[m.group(1).lower()] = m.group(5)

    # `login_bloqueos`: `login_empleado` escribe (anota los fallos) y NO puede pedir
    # token, porque es la función que lo entrega. Su defensa es el límite de
    # intentos por IP (supabase_login_limite.sql, 2-oct-2026).
    DEFENSAS = re.compile(r'escritura_ok_|auth\.uid\s*\(|puede_admin|_ok_\s*\(|login_bloqueos', re.I)
    for fn, cuerpo in sorted(ultima.items()):
        if fn not in con_grant: continue
        escribe = re.search(r'\b(insert\s+into|update\s+public\.|delete\s+from)\b',
                            cuerpo, re.I)
        if not escribe or DEFENSAS.search(cuerpo): continue
        falla('escritura', '`%s` escribe en la base, cualquiera puede llamarla con '
                           'la clave publicable (que va en el HTML) y no comprueba '
                           'el token de la tienda. Añade `escritura_ok_(p_store, '
                           'p_token)` al principio, como las demás.' % fn)


# ── Residuo de la tienda de origen ──────────────────────────
# 2-oct-2026: al revisar la copia antes del piloto aparecieron, ejecutándose, el
# título «1217-HUAWEI HES ANGELÓPOLIS» y el nombre «HORARIOS 1217» del Excel de
# horarios para TODAS las tiendas, y una `STORE = '1217'` en dos scripts. Los
# comentarios que cuentan de dónde vino cada cosa están bien; lo que no puede
# haber es código que se ejecute con la tienda de origen escrita.
# Se mira lo que queda después de quitar comentarios. `hes1217_` y la ruta
# `/tablero-hes1217/` son A PROPÓSITO: es el prefijo con que el planeador separa
# las dos apps que comparten origen en GitHub Pages.
def r_residuo_origen():
    import glob

    def en_blanco(m):
        return re.sub(r'[^\n]', ' ', m.group(0))

    def sin_comentarios(t, ext):
        t = re.sub(r'/\*.*?\*/', en_blanco, t, flags=re.S)
        if ext == '.html':
            t = re.sub(r'<!--.*?-->', en_blanco, t, flags=re.S)
        if ext in ('.html', '.js'):
            t = re.sub(r'(?<![:"\'])//[^\n]*', '', t)
        if ext == '.py':
            t = re.sub(r'""".*?"""', en_blanco, t, flags=re.S)
            t = re.sub(r'#[^\n]*', '', t)
        return t

    MALO = re.compile(r'1217|angel[oó]polis', re.I)
    PERMITIDO = re.compile(r'hes1217_|/tablero-hes1217/', re.I)
    for ext in ('.html', '.js', '.py'):
        for p in sorted(glob.glob('*' + ext)):
            if p in ('verificar.py', 'configurar.py'):
                continue
            t = leer(p)
            if t is None:
                continue
            for i, linea in enumerate(sin_comentarios(t, ext).split('\n'), 1):
                if MALO.search(PERMITIDO.sub('', linea)):
                    falla('origen', '%s:%d trae la tienda de origen escrita en código que '
                                    'se ejecuta (%s). En una copia multi-tienda sale para '
                                    'TODAS las tiendas: sácala de la sesión.'
                                    % (p, i, linea.strip()[:80]))


# ── Sintaxis de los .sql ────────────────────────────────────
# 2-oct-2026: `supabase_candado_ventas.sql` llegó al editor de Supabase con un
# `IF sig <> CASE n WHEN … THEN … END THEN`: plpgsql corta la condición en el
# primer THEN que ve y falla con «syntax error at end of input». Nadie lo vio
# antes de pegar porque aquí no hay una base donde correrlo. El parser REAL de
# Postgres (pglast) sí lo caza: se le pasa cada archivo y el cuerpo de cada
# bloque DO y de cada format($f$…$f$). Solo SINTAXIS; que existan las tablas y
# columnas solo lo dice pegarlo. Los cuerpos de trigger (usan NEW) no se miran.
def r_sql_sintaxis():
    import glob
    try:
        import valida_sql
    except Exception:
        aviso('sql_sintaxis', 'sin `pip install pglast` no se comprobó la sintaxis de los '
                              '.sql: un error de plpgsql solo saldría al pegarlo en Supabase.')
        return
    archivos = sorted(glob.glob('supabase_*.sql')) + ['quitar_mrfix.sql', 'demo_tienda.sql',
                                                     'candado_exigir.sql']
    for p in archivos:
        if p == 'supabase_TODO.sql' or leer(p) is None:
            continue
        for x in valida_sql.validar(p):
            if x.startswith(('SQL:', 'DO plpgsql', 'format()')):
                falla('sql_sintaxis', '%s no es SQL válido para Postgres: %s' % (p, x[:140]))


def r_columna_nueva():
    """Una columna añadida a un CREATE TABLE necesita ADEMÁS su ALTER.

    31-ago-2026: se le añadieron ocho columnas a `apartados` y tres a `tiendas`
    para que el SQL se pudiera montar desde cero. Pero `CREATE TABLE IF NOT
    EXISTS` no toca una tabla que ya existe —ni añade columnas ni cambia
    tipos—, así que en la base de la tienda de origen, y en la del intento que
    se cortó a la mitad, esas columnas seguían sin aparecer y el pegado moría
    exactamente igual que antes. El arreglo parecía puesto y no lo estaba.

    Compara contra el último commit: columna que no estaba y ahora sí, tiene que
    tener su `ADD COLUMN IF NOT EXISTS` en algún .sql. Solo mira lo que cambia,
    que es cuando se comete el error."""
    staged = '--staged' in sys.argv
    cambiados = [c for c in git_cambiados(staged) if c.endswith('.sql')
                 and c != 'supabase_TODO.sql']
    if not cambiados: return

    todo = '\n'.join(_sql_sin_comentarios(leer(p) or '')
                     for p in sorted(os.listdir(BASE))
                     if re.match(r'supabase_.*\.sql$', p) and p != 'supabase_TODO.sql')
    con_alter = set()
    for m in re.finditer(r'alter\s+table\s+(?:if\s+exists\s+)?(?:public\.)?(\w+)([^;]*);',
                         todo, re.I | re.S):
        for c in re.finditer(r'add\s+column\s+if\s+not\s+exists\s+(\w+)', m.group(2), re.I):
            con_alter.add((m.group(1).lower(), c.group(1).lower()))

    def columnas(texto):
        out = collections.defaultdict(set)
        for m in re.finditer(r'create\s+table\s+(?:if\s+not\s+exists\s+)?(?:public\.)?(\w+)\s*\((.*?)\n\s*\);',
                             _sql_sin_comentarios(texto), re.I | re.S):
            for linea in m.group(2).split('\n'):
                c = re.match(r'(\w+)\s+\w', linea.strip())
                if c and c.group(1).lower() not in NO_COLUMNA:
                    out[m.group(1).lower()].add(c.group(1).lower())
        return out

    for arch in cambiados:
        ahora = leer(arch)
        if ahora is None: continue
        try:
            r = subprocess.run(['git', 'show', 'HEAD:./' + arch], cwd=BASE,
                               capture_output=True, timeout=20,
                               encoding='utf-8', errors='replace')
            if r.returncode != 0: continue          # archivo nuevo
            antes = r.stdout or ''
        except (OSError, subprocess.SubprocessError):
            continue
        viejas, nuevas = columnas(antes), columnas(ahora)
        for tabla, cols in nuevas.items():
            if tabla not in viejas: continue        # tabla nueva: nada que arreglar
            for col in sorted(cols - viejas[tabla]):
                if (tabla, col) not in con_alter:
                    falla('columna-nueva',
                          '%s añade `%s.%s` al CREATE TABLE, pero ningún .sql la '
                          'añade con ALTER ... ADD COLUMN IF NOT EXISTS. Donde la '
                          'tabla ya existe, el CREATE no hace nada y la columna '
                          'no aparece — el arreglo parece puesto y no lo está.'
                          % (arch, tabla, col))


def r_repegable():
    """Que el SQL se pueda pegar DOS veces. La segunda es la que importa.

    31-ago-2026, montando la primera copia: el pegado murió tres veces, y la
    tercera fue por esto — «42P13: cannot change return type of existing
    function ... DROP FUNCTION login_empleado(text) first».

    Es el error que solo aparece cuando ya hubo un intento. Un pegado que se
    corta a la mitad deja media base creada, y el SQL Editor de Supabase no
    siempre lo deshace; a partir de ahí, arreglar el archivo no basta: hay que
    poder repegarlo entero sobre lo que quedó. Seis funciones se redefinen más
    abajo con otras columnas y su PRIMERA definición no llevaba `DROP` delante,
    así que chocaba con la versión que había dejado el intento anterior.

    Lo mismo valía para una policy y un constraint, que tampoco tienen
    `IF NOT EXISTS`.

    Excepción reconocida: un bloque `DO $$ … execute format('drop policy …')`
    que borra las políticas de una tabla por nombre desde `pg_policies`. Eso ya
    deja limpio, sean las que sean, y es lo que hace `cuenta_subgerente`."""
    try:
        import armar_sql
        fuentes = armar_sql.LISTA
    except Exception:
        aviso('repegar', 'no se pudo leer el orden de armar_sql.py; no se '
                         'comprobó que el SQL se pueda pegar dos veces.')
        return

    texto, marcas, pos = [], [], 0
    for n in fuentes:
        s = leer(n)
        if s is None: continue
        marcas.append((pos, n)); texto.append(s + '\n'); pos += len(s) + 1
    junto = ''.join(texto)
    limpio = re.sub(r'--[^\n]*', lambda m: ' ' * len(m.group(0)), junto)
    limpio = re.sub(r'/\*.*?\*/', lambda m: ' ' * len(m.group(0)), limpio, flags=re.S)

    def archivo_de(p):
        q = '?'
        for ini, n in marcas:
            if ini <= p: q = n
            else: break
        return q

    def hay_antes(rx, hasta):
        return bool(re.search(rx, limpio[:hasta], re.I))

    # 1 · Funciones que cambian de tipo de retorno: TODAS sus definiciones
    #     necesitan DROP delante, no solo las de después de la primera.
    firmas = collections.defaultdict(list)
    for m in re.finditer(r'create\s+(?:or\s+replace\s+)?function\s+(?:public\.)?(\w+)\s*\('
                         r'(.*?)\)\s*returns\s+(.*?)(?:language|as\s*\$\$)',
                         limpio, re.I | re.S):
        firmas[m.group(1).lower()].append((m.start(), ' '.join(m.group(3).split()).lower()))
    for fn, apariciones in sorted(firmas.items()):
        if len({r for _, r in apariciones}) < 2: continue
        for p, _ in apariciones:
            if not hay_antes(r'drop\s+function\s+if\s+exists\s+(?:public\.)?%s\s*\('
                             % re.escape(fn), p):
                falla('repegar', '%s define `%s`, que en este mismo pegado se '
                                 'redefine con otras columnas, y no lleva DROP '
                                 'delante. Repegar da 42P13 y muere ahí.'
                      % (archivo_de(p), fn))
                break

    # 2 · Policies: o DROP POLICY IF EXISTS por nombre, o el borrado dinámico.
    for m in re.finditer(r'create\s+policy\s+("[^"]+"|\w+)\s+on\s+(?:public\.)?(\w+)',
                         limpio, re.I):
        nom, tabla = m.group(1).strip('"'), m.group(2)
        if hay_antes(r'drop\s+policy\s+if\s+exists\s+"?%s"?\s+on\s+(?:public\.)?%s\b'
                     % (re.escape(nom), re.escape(tabla)), m.start()):
            continue
        if hay_antes(r"execute\s+format\s*\(\s*'drop\s+policy[^']*'\s*,", m.start()):
            continue                      # el bloque DO las borra todas por nombre
        falla('repegar', '%s crea la policy «%s» sobre %s sin borrarla antes. '
                         'Repegar da «policy already exists».'
              % (archivo_de(m.start()), nom, tabla))

    # 3 · Lo que no tiene IF NOT EXISTS y hay que borrar a mano.
    for m in re.finditer(r'add\s+constraint\s+(\w+)', limpio, re.I):
        nom = m.group(1)
        if not hay_antes(r'drop\s+constraint\s+if\s+exists\s+%s\b' % re.escape(nom), m.start()):
            falla('repegar', '%s añade el constraint `%s` sin borrarlo antes. '
                             'Repegar da «constraint already exists».'
                  % (archivo_de(m.start()), nom))
    for m in re.finditer(r'create\s+(?:unique\s+)?index\s+(?!concurrently)'
                         r'(if\s+not\s+exists\s+)?(\w+)', limpio, re.I):
        if not m.group(1):
            falla('repegar', '%s crea el índice `%s` sin IF NOT EXISTS.'
                  % (archivo_de(m.start()), m.group(2)))
    for m in re.finditer(r'create\s+table\s+(if\s+not\s+exists\s+)?(?:public\.)?(\w+)',
                         limpio, re.I):
        if not m.group(1):
            falla('repegar', '%s crea la tabla `%s` sin IF NOT EXISTS.'
                  % (archivo_de(m.start()), m.group(2)))
    for m in re.finditer(r'create\s+(?:constraint\s+)?trigger\s+(\w+)', limpio, re.I):
        nom = m.group(1)
        if not hay_antes(r'drop\s+trigger\s+if\s+exists\s+%s\b' % re.escape(nom), m.start()):
            falla('repegar', '%s crea el trigger `%s` sin borrarlo antes.'
                  % (archivo_de(m.start()), nom))


def r_columna_existe():
    """Simula el pegado y comprueba que cada columna exista YA cuando se usa.

    31-ago-2026, montando la primera copia. El pegado murió dos veces seguidas,
    las dos por lo mismo y las dos a mitad del archivo:

      · «column a.venta_id does not exist» — la columna se añade en
        `supabase_preventa_series.sql`, veinte archivos DESPUÉS de que
        `inventario_vivo` la use.
      · Y al mirar la tabla entera: `apartados.color`, `.precio` y
        `.transaccion` no las creaba NINGÚN archivo. Estaban puestas a mano en
        el panel de la tienda de origen, como `tiendas.vendedores`.

    Por qué no se veía: una función `LANGUAGE sql` se valida al crearse, así que
    esto solo revienta montando desde cero. En la tienda que ya funciona, las
    columnas existen y todo pasa.

    Recorre el SQL en el orden en que se pega, va construyendo el esquema con
    los CREATE TABLE / ALTER ADD COLUMN según aparecen, y comprueba cada
    `alias.columna` contra lo que existe en ese punto.

    No es un parser de SQL. Solo mira alias que apuntan a una tabla conocida, y
    descarta el alias que en el mismo cuerpo nombra también a un CTE o a una
    subconsulta —`aparador a` junto a `public.apartados a`, que es real y sale
    en `supabase_venta_exhibicion.sql`—. Prefiere callar a acusar en falso: lo
    que no puede resolver, no lo reporta."""
    try:
        import armar_sql
        fuentes = armar_sql.LISTA
    except Exception:
        # Sin el orden real no se puede simular el pegado: el orden ES la
        # comprobación. Mejor no mirar que mirar en un orden inventado.
        aviso('columna', 'no se pudo leer el orden de armar_sql.py, así que no '
                         'se comprobó que las columnas existan al usarse.')
        return

    texto, marcas = [], []
    pos = 0
    for n in fuentes:
        s = leer(n)
        if s is None: continue
        marcas.append((pos, n))
        texto.append(s + '\n')
        pos += len(s) + 1
    junto = ''.join(texto)
    # Los comentarios se blanquean, no se borran: si se movieran las posiciones,
    # cada hallazgo señalaría al archivo de al lado.
    limpio = re.sub(r'--[^\n]*', lambda m: ' ' * len(m.group(0)), junto)
    limpio = re.sub(r'/\*.*?\*/', lambda m: ' ' * len(m.group(0)), limpio, flags=re.S)

    def archivo_de(p):
        q = '?'
        for ini, n in marcas:
            if ini <= p: q = n
            else: break
        return q

    NO_ALIAS = {'set', 'where', 'on', 'using', 'select', 'values', 'group', 'order',
                'limit', 'returning', 'left', 'inner', 'outer', 'join', 'and', 'as'}

    esquema = collections.defaultdict(set)
    eventos = []
    for m in re.finditer(r'create\s+table\s+(?:if\s+not\s+exists\s+)?(?:public\.)?(\w+)\s*\((.*?)\n\s*\);',
                         limpio, re.I | re.S):
        eventos.append((m.start(), 'tabla', m.group(1).lower(), m.group(2), 0))
    for m in re.finditer(r'alter\s+table\s+(?:if\s+exists\s+)?(?:public\.)?(\w+)([^;]*);',
                         limpio, re.I | re.S):
        eventos.append((m.start(), 'alter', m.group(1).lower(), m.group(2), 0))
    cuerpos = [(x.start(), x.end()) for x in re.finditer(r'\$\$.*?\$\$', limpio, re.S)]
    for m in re.finditer(r'\$\$(.*?)\$\$', limpio, re.S):
        eventos.append((m.start(), 'uso', None, m.group(1), m.start(1)))
    for m in re.finditer(r'(?m)^\s*(select\s.*?);', limpio, re.I | re.S):
        if not any(a <= m.start() < b for a, b in cuerpos):
            eventos.append((m.start(), 'uso', None, m.group(1), m.start(1)))
    eventos.sort(key=lambda e: e[0])

    rotas = {}
    for _, clase, tabla, cuerpo, base in eventos:
        if clase == 'tabla':
            for linea in cuerpo.split('\n'):
                c = re.match(r'(\w+)\s+\w', linea.strip())
                if c and c.group(1).lower() not in NO_COLUMNA:
                    esquema[tabla].add(c.group(1).lower())
        elif clase == 'alter':
            for m in re.finditer(r'add\s+column\s+(?:if\s+not\s+exists\s+)?(\w+)', cuerpo, re.I):
                esquema[tabla].add(m.group(1).lower())
            for m in re.finditer(r'rename\s+column\s+(\w+)\s+to\s+(\w+)', cuerpo, re.I):
                esquema[tabla].discard(m.group(1).lower())
                esquema[tabla].add(m.group(2).lower())
            for m in re.finditer(r'drop\s+column\s+(?:if\s+exists\s+)?(\w+)', cuerpo, re.I):
                esquema[tabla].discard(m.group(1).lower())
        else:
            alias, ambiguos = {}, set()
            for m in re.finditer(r'\b(?:from|join|update|into)\s+(?:public\.)?(\w+)\s+'
                                 r'(?:as\s+)?(\w+)\b', cuerpo, re.I):
                fuente, al = m.group(1).lower(), m.group(2).lower()
                if al in NO_ALIAS: continue
                if fuente in esquema:
                    if al in alias and alias[al] != fuente: ambiguos.add(al)
                    alias[al] = fuente
                else:
                    # CTE o tabla que no conocemos: el alias deja de ser fiable.
                    ambiguos.add(al)
            for al, tabla in alias.items():
                if al in ambiguos: continue
                for m in re.finditer(r'\b%s\.(\w+)\b' % re.escape(al), cuerpo):
                    col = m.group(1).lower()
                    if col in esquema[tabla]: continue
                    p = base + m.start()
                    rotas.setdefault((tabla, col), (archivo_de(p), al))

    for (tabla, col), (arch, al) in sorted(rotas.items()):
        falla('columna', '%s usa `%s.%s`, que en ese punto del pegado no existe. '
                         'O la columna no la crea ningún .sql —está puesta a mano '
                         'en la base de origen— o el ALTER que la añade va '
                         'después. El pegado muere ahí y deja la base a medias.'
              % (arch, tabla, col))


def r_tipo_columna():
    """Que una columna se use con el tipo con el que está declarada.

    31-ago-2026, montando la primera copia: `tiendas.vendedores` se declaró
    `text[]` y `supabase_hoja_auth.sql` la comprueba con
    `jsonb_array_elements_text(vendedores)`. El pegado del SQL se cortó a la
    mitad —línea 666 de 7.400— con «function jsonb_array_elements_text(text[])
    does not exist», con la base a medio montar.

    Lo insidioso es que la app no lo habría notado: PostgREST convierte el array
    de JavaScript a `text[]` o a `jsonb` indistintamente, y `to_jsonb()` lo
    devuelve igual en los dos casos. Todo el camino que se prueba desde el
    navegador funciona con el tipo equivocado; lo que truena es el SQL, y solo
    al montarlo desde cero — o sea, en la tienda nueva y no en la que ya
    funciona.

    Mira las tres formas que distinguen un tipo de otro: las funciones de jsonb,
    `unnest()` (que pide array de verdad) y el operador `->>`.

    No entiende SQL: empareja por nombre de columna, así que dos tablas con
    columnas del mismo nombre y distinto tipo la confundirían. Hoy no las hay, y
    cuando las haya vale más un falso positivo que un pegado a medias."""
    fuentes = sorted(p for p in os.listdir(BASE)
                     if re.match(r'supabase_.*\.sql$', p) and p != 'supabase_TODO.sql')
    s = '\n'.join(_sql_sin_comentarios(leer(p) or '') for p in fuentes)

    tipos = {}
    def anotar(col, tipo):
        tipos.setdefault(col.lower(), set()).add(tipo.lower())
    for m in re.finditer(r'create\s+table\s+(?:if\s+not\s+exists\s+)?(?:public\.)?\w+\s*\((.*?)\n\s*\);',
                         s, re.I | re.S):
        for linea in m.group(1).split('\n'):
            c = re.match(r'(\w+)\s+(\w+(?:\[\])?)', linea.strip())
            if c and c.group(1).lower() not in NO_COLUMNA:
                anotar(c.group(1), c.group(2))
    for m in re.finditer(r'alter\s+table\s+(?:public\.)?\w+\s+add\s+column\s+'
                         r'(?:if\s+not\s+exists\s+)?(\w+)\s+(\w+(?:\[\])?)', s, re.I):
        anotar(m.group(1), m.group(2))

    def tipo(c):
        return tipos.get(c.lower(), set())

    def es_json(t): return bool(t & {'jsonb', 'json'})
    def es_array(t): return any('[]' in x for x in t)

    for rx, quiere, como in [
        (r'jsonb_array_elements(?:_text)?\s*\(\s*(?:\w+\.)?(\w+)\s*\)',
         es_json, 'jsonb'),
        (r'unnest\s*\(\s*(?:\w+\.)?(\w+)\s*\)', es_array, 'un array (text[])'),
        (r'\b(?:\w+\.)?(\w+)\s*->>?\s*[\'"\w]', es_json, 'jsonb'),
    ]:
        for m in re.finditer(rx, s, re.I):
            col = m.group(1)
            t = tipo(col)
            if t and not quiere(t):
                falla('tipo', '`%s` está declarada %s y se usa como %s. El SQL '
                              'truena al pegarlo en una base nueva («function ... '
                              'does not exist») y deja la base a medio montar; '
                              'desde la app no se nota.'
                      % (col, '/'.join(sorted(t)), como))


def r_proyecto():
    """Que esta copia no apunte a la base de la tienda de la que salió.

    31-ago-2026: el clon se hizo «sin nada de la tienda de origen», pero la URL
    y la clave de Supabase estaban escritas en diez archivos con cinco nombres
    de variable distintos (`SB_URL`, `SB_URL_AD`, `SB_URL_CS`, `SB_URL_CO`,
    `SUPABASE_URL`) y se quedaron las de la 1217. Publicado así, el tablero de
    otra tienda abre, entra y **guarda ventas en la base que está vendiendo**:
    descuenta stock ajeno y mete comisiones a nombre de gente de otra tienda.
    No da ningún error — funciona, contra la base equivocada.

    Se apoya en `configurar.py`, que es quien sabe dónde están escritas; tener
    dos listas de archivos sería tener una desactualizada.

    Con remoto FALLA y sin remoto avisa. Sin remoto el commit es local y no
    expone nada, y bloquearlo dejaría al repo sin poder guardar trabajo antes
    de que exista el proyecto nuevo. En cuanto hay a dónde publicar, el push
    llega a los celulares del equipo y entonces sí es un error que para todo.
    """
    try:
        import configurar
    except Exception as e:                      # noqa: BLE001 — da igual el motivo
        falla('proyecto', 'no se pudo leer configurar.py (%s). Es quien sabe a '
                          'qué base apunta cada pantalla; sin él, nadie lo mira.'
              % str(e)[:70])
        return

    refs, claves, faltan = configurar.estado()
    if faltan:
        falla('proyecto', 'configurar.py espera archivos que no están: %s'
              % ', '.join(faltan))
    if not refs:
        falla('proyecto', 'ninguna pantalla tiene URL de Supabase escrita: la '
                          'app no tiene con qué hablar con la base.')
        return

    if len(refs) > 1:
        falla('proyecto', 'las pantallas apuntan a %d proyectos distintos (%s). '
                          'Unas escribirían en una base y otras en otra, sin '
                          'error. Corre: python configurar.py <URL> <clave>'
              % (len(refs), '; '.join('%s: %s' % (r, ', '.join(ps))
                                      for r, ps in sorted(refs.items()))))
    if len(claves) > 1:
        falla('proyecto', 'hay %d claves publicables distintas en uso. La que no '
                          'corresponda al proyecto da «Invalid API key» en esa '
                          'pantalla y en ninguna otra.' % len(claves))

    if ORIGEN not in refs:
        return
    hay_remoto = False
    try:
        r = subprocess.run(['git', 'remote'], cwd=BASE, capture_output=True,
                           timeout=20, encoding='utf-8', errors='replace')
        hay_remoto = r.returncode == 0 and bool((r.stdout or '').strip())
    except (OSError, subprocess.SubprocessError):
        pass                # sin git ya falla r_git; aquí basta con no publicar
    aviso_o_falla = falla if hay_remoto else aviso
    aviso_o_falla('proyecto',
                  'esta copia sigue apuntando a la base de la tienda de origen '
                  '(%s), en %d archivos. Una venta capturada desde aquí se '
                  'escribe en la tienda que está vendiendo. Corre: '
                  'python configurar.py <URL> <clave publicable>'
                  % (ORIGEN, len(refs[ORIGEN])))


def main():
    staged = '--staged' in sys.argv
    # Va PRIMERA: si git no contesta, las reglas que lo consultan no corren, y
    # conviene saberlo antes de leer 24 «ok» que no cubren lo que parecen.
    r_git()
    r_proyecto(); r_tipo_columna(); r_columna_existe(); r_repegable(); r_columna_nueva(); r_escritura_con_token(); r_argumentos_cruzados(); r_residuo_origen(); r_sql_sintaxis()
    r_sintaxis(); r_helpers(); r_version(staged); r_copias(); r_puestos_gestion()
    r_sesion_prefijada(); r_cupo()
    r_preventa_sb(); r_preventa_stock(); r_cargas_sb(); r_lectura_con_escritura()
    r_porteros(); r_contrato_sql(); r_join_sql()
    r_sql_volatilidad(); r_galeria(); r_alias_variable(); r_returns_table_drop(); r_funcion_repetida()
    r_secretos(); r_silencios(); r_cadenas(); r_precache(); r_paleta(); r_scripts_locales(); r_pruebas()

    for regla, msg in avisos:
        print('  aviso  [%s] %s' % (regla, msg))
    for regla, msg in fallas:
        print('  FALLA  [%s] %s' % (regla, msg))

    if fallas:
        print('\n%d problema(s). No subas esto todavía.' % len(fallas))
        return 1
    print('\nTodo en orden%s.' % (' (%d aviso[s])' % len(avisos) if avisos else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
