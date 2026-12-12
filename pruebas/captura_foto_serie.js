/* ============================================================
   La foto, la serie y lo que se guarda tienen que ser del MISMO equipo
   ============================================================
   Corre en cada commit desde `verificar.py`. El mismo archivo vive en
   tablero-hes1217 y en tablero-odemas: solo cambia el prefijo de localStorage.

   Nació del 9-dic-2026 en la 1217. Se tomó la foto de unos FreeBuds y, en la
   misma ficha, se tecleó la serie de una MatePad. Se guardó la MatePad con
   producto, precio y foto de FreeBuds; el inventario descontó unos audífonos
   que seguían en la tienda y nada avisó. Revisando ese caso salieron otros
   tres huecos que dejaban pasar lo mismo por otro lado:

     1. Serie cambiada a mano: la serie que se guarda no es la que leyó la foto.
     2. Foto pendiente: una foto abandonada con «‹» se iba con la venta
        siguiente escrita a mano, y una lectura tardía rellenaba otra ficha.
     3. Serie repetida: el servidor descarta la segunda venta de una serie en el
        día respondiendo «ok», y la app decía «Agregada ✓».
     4. La lupa: una respuesta tardía pintaba la foto de una venta en la
        ventana de otra.

   Datos de mentira: series inventadas con la forma de las reales.
   ============================================================ */
'use strict';
const fs = require('fs'), path = require('path');
const html = fs.readFileSync(path.join(__dirname, '..', 'captura_series.html'), 'utf8');
const { crearEntorno } = require('./dom.js');

const PRE = /odemas/i.test(path.resolve(__dirname, '..')) ? 'odemas' : 'hes1217';
const EQUIPO = ['Jorge Medina Rejon', 'Luis de Jesus Ortega Vidal'];
const STORE  = { store_id:'1217', nombre:'Angelopolis', gas_url:'https://gas.example/exec',
                 gas_token:'t', vendedores:EQUIPO };
const EMP    = { empno:'2', nombre:'Luis de Jesus Ortega Vidal', puesto:'asesor' };

const FREEBUDS = '5SKXC00000000001';
const MATEPAD  = '6RGUN00000000002';
const DESC_FB  = 'AUDIF IN EAR HW F-BUDS PRO 5 NG';

/* Una red de mentira que contesta lo que cada escenario diga, y anota qué se
   mandó. Lo que no conoce lo rechaza, como el entorno por defecto. */
function red(responder){
  const llamadas = [];
  const fetch = (url, op) => {
    const fn = String(url).split('/rpc/')[1] || '';
    let cuerpo = {};
    try{ cuerpo = JSON.parse((op && op.body) || '{}'); }catch(e){ cuerpo = {}; }
    llamadas.push({ fn, cuerpo });
    const r = responder(fn, cuerpo);
    if(r === undefined) return Promise.reject(new Error('sin red'));
    return Promise.resolve(r).then(d => ({ ok:true, status:200, json: async () => d }));
  };
  return { fetch, llamadas };
}

function arrancar(opciones){
  const o = opciones || {};
  const ls = { [PRE + '_store']: JSON.stringify(STORE), [PRE + '_empleado']: JSON.stringify(EMP) };
  return crearEntorno({
    html, ruta: '/t/captura_series.html',
    ls: Object.assign(ls, o.ls || {}),
    fetch: o.fetch,
    // `lector_etiqueta.js` llega por <script src>, que el entorno no baja.
    extras: { LECTOR: o.lector || { leerEtiqueta: async () => ({}), claseCodigo: () => '' } }
  });
}

// Deja correr las promesas pendientes (la cola de Supabase es async).
const esperar = async () => { for(let i = 0; i < 25; i++) await new Promise(r => setImmediate(r)); };
const fallos = [];
const ok = (t, c, extra) => { if(!c) fallos.push(t + (extra ? ' -> ' + extra : '')); };

function llenar(s, serie, sku, desc, precio){
  s.el('serie').value = serie; s.el('sku').value = sku || '';
  s.el('desc').value = desc || ''; s.el('precio').value = precio || '';
  s.caja.setVend(EQUIPO[1]);
}
const cola  = s => s.lsJson(PRE + '_sb_pend') || [];
const aviso = s => s.el('modalAviso').classList.contains('show');
const seguro = s => s.el('modalSeguro').classList.contains('show');
/* Llamar y leer sin reventar: contra una versión vieja del archivo (sin el
   arreglo) la prueba tiene que decir QUÉ falla, no morir en la primera línea. */
const llamar = (s, nombre, ...a) => typeof s.caja[nombre] === 'function'
  ? s.caja[nombre](...a) : fallos.push('no existe ' + nombre);
const leer = (s, codigo) => { try{ return s.correr(codigo); }catch(e){ return '(error: ' + e.message + ')'; } };

(async function(){

/* ── 1 · El caso del 9-dic: foto de FreeBuds, serie de MatePad ─────────── */
{
  const s = arrancar();
  ok('la pantalla arranca', !s.err, s.err);
  if(!s.err){
    leer(s, `_lecturaFoto = { serie:'${FREEBUDS}', desc:'${DESC_FB}', sku:'6942103108576' };`);
    llenar(s, MATEPAD, '6942103108576', DESC_FB, '3299');
    s.el('btnAdd').onclick();
    ok('serie distinta a la de la foto: avisa antes de guardar', aviso(s));
    ok('y NO abre el seguro (no se puede guardar sin decidir)', !seguro(s));
    const txt = s.el('avTxt').innerHTML;
    ok('el aviso dice las dos series', txt.indexOf(FREEBUDS) >= 0 && txt.indexOf(MATEPAD) >= 0, txt);
    ok('y que el producto es el de la foto', txt.indexOf(DESC_FB) >= 0, txt);

    // «Sí, es el mismo producto» → sigue al seguro y se guarda
    llamar(s, 'avisoSerieSigue');
    ok('confirmado, sigue al seguro', seguro(s) && !aviso(s));
    s.caja.finalizarVenta(false);
    ok('y la venta se encola con la serie escrita', cola(s).length === 1 && cola(s)[0].p_serie === MATEPAD,
       JSON.stringify(cola(s).map(c => c.p_serie)));
  }
}
{
  // «No · empezar con otra foto» → ficha vacía, nada guardado
  const s = arrancar();
  if(!s.err){
    leer(s, `_lecturaFoto = { serie:'${FREEBUDS}', desc:'${DESC_FB}', sku:'6942103108576' };`);
    llenar(s, MATEPAD, '6942103108576', DESC_FB, '3299');
    s.el('btnAdd').onclick();
    llamar(s, 'avisoSerieOtraFoto');
    ok('«otra foto» no guarda nada', cola(s).length === 0 && !seguro(s));
    ok('y vacía la ficha: la foto nueva no pisaría la serie escrita',
       !s.el('serie').value && !s.el('sku').value && !s.el('desc').value && !s.el('precio').value);
    ok('y suelta la lectura vieja', leer(s, '_lecturaFoto') === null);
  }
}
{
  // Corregir una letra del OCR NO es otro producto
  const s = arrancar();
  if(!s.err){
    leer(s, `_lecturaFoto = { serie:'${FREEBUDS}', desc:'${DESC_FB}', sku:'1' };`);
    llenar(s, FREEBUDS.replace('5SKXC', 'SSKXC'), '1', DESC_FB, '3299');   // la S leída como 5
    s.el('btnAdd').onclick();
    ok('corregir 1 carácter del OCR no avisa', !aviso(s) && seguro(s));
  }
}
{
  // Escrita a mano sin foto: no hay contra qué comparar
  const s = arrancar();
  if(!s.err){
    llenar(s, MATEPAD, '1', 'Tablet', '9999');
    s.el('btnAdd').onclick();
    ok('sin foto leída no avisa', !aviso(s) && seguro(s));
  }
}

/* ── 2 · La foto pendiente no se va con otra venta ─────────────────────── */
{
  const s = arrancar();
  if(!s.err){
    leer(s, `lastPhoto = Promise.resolve('data:image/jpeg;base64,AAAA');
              _lecturaFoto = { serie:'${FREEBUDS}', desc:'${DESC_FB}', sku:'1' };`);
    s.el('btnVolver1').onclick();          // la abandona
    s.el('btnMano').onclick();             // y captura otra cosa a mano
    llenar(s, MATEPAD, '2', 'Tablet', '9999');
    s.el('btnAdd').onclick();
    ok('tras «‹» la lectura vieja no hace saltar el aviso', !aviso(s));
    s.caja.finalizarVenta(false);
    ok('y la venta escrita a mano NO se lleva la foto abandonada',
       leer(s, 'Object.keys(photoMap).length') === 0);
  }
}
{
  // Contraprueba: sin «‹», la foto SÍ va con su venta (si no, lo de arriba no prueba nada)
  const s = arrancar();
  if(!s.err){
    leer(s, `lastPhoto = Promise.resolve('data:image/jpeg;base64,AAAA');`);
    llenar(s, FREEBUDS, '1', DESC_FB, '3299');
    s.el('btnAdd').onclick();
    s.caja.finalizarVenta(false);
    ok('la foto de la captura sí viaja con su venta', leer(s, 'Object.keys(photoMap).length') === 1);
    ok('y queda soltada para la siguiente', leer(s, 'lastPhoto') === null);
  }
}
{
  // Una lectura que llega después de «‹» no rellena la ficha
  let soltar = null;
  const lector = { leerEtiqueta: () => new Promise(r => { soltar = r; }), claseCodigo: () => '' };
  const s = arrancar({ lector });
  if(!s.err){
    const p = s.caja.processImage({});
    await esperar();
    s.el('btnVolver1').onclick();
    soltar({ upc:'', serie: FREEBUDS });
    await p;
    ok('la lectura tardía no escribe la serie en otra captura', !s.el('serie').value, s.el('serie').value);
    ok('ni deja su lectura para comparar', leer(s, '_lecturaFoto') === null);
  }
}
{
  // Contraprueba: sin «‹», la lectura sí llena y se anota
  let soltar = null;
  const lector = { leerEtiqueta: () => new Promise(r => { soltar = r; }), claseCodigo: () => '' };
  const s = arrancar({ lector });
  if(!s.err){
    const p = s.caja.processImage({});
    await esperar();
    soltar({ upc:'', serie: FREEBUDS });
    await p;
    ok('la lectura a tiempo llena la serie', s.el('serie').value === FREEBUDS, s.el('serie').value);
    ok('y se anota para compararla al guardar',
       leer(s, '_lecturaFoto && _lecturaFoto.serie') === FREEBUDS);
  }
}

/* ── 3 · Serie repetida ────────────────────────────────────────────────── */
{
  // Desde este teléfono se caza antes de guardar
  const hoy = new Date().toLocaleDateString('es-MX');
  const previa = [{ id:'i1', serie: MATEPAD, sku:'1', desc: DESC_FB, precio:'3299',
                    vend: EQUIPO[1], fecha: hoy, hora:'18:10', seguro:false }];
  const s = arrancar({ ls: { [PRE + '_series_v1']: JSON.stringify(previa) } });
  if(!s.err){
    llenar(s, MATEPAD, '2', 'Tablet', '9999');
    s.el('btnAdd').onclick();
    ok('serie ya capturada hoy aquí: avisa y no abre el seguro', aviso(s) && !seguro(s));
    ok('y dice a qué hora y como qué se capturó', s.el('avTxt').innerHTML.indexOf('18:10') >= 0 &&
       s.el('avTxt').innerHTML.indexOf(DESC_FB) >= 0, s.el('avTxt').innerHTML);
  }
}
{
  // El servidor la descarta por repetida: se dice, sale de la lista y su foto no sube
  const n = red(fn => fn === 'venta_guardar' ? { ok:true, duplicada:true }
                    : fn === 'venta_foto_guardar' ? { ok:true } : undefined);
  const s = arrancar({ fetch: n.fetch });
  if(!s.err){
    leer(s, `lastPhoto = Promise.resolve('data:image/jpeg;base64,AAAA');`);
    llenar(s, MATEPAD, '2', 'Tablet', '9999');
    s.el('btnAdd').onclick();
    s.caja.finalizarVenta(false);
    await esperar();
    ok('repetida en el servidor: se avisa', aviso(s), s.el('avTxt').innerHTML);
    ok('el aviso dice que NO se guardó', s.el('avTxt').innerHTML.indexOf('NO se guardó') >= 0);
    ok('sale de la lista de hoy', !(s.lsJson(PRE + '_series_v1') || []).some(i => i.serie === MATEPAD));
    ok('y su foto no se sube (quedaría suelta)', !n.llamadas.some(l => l.fn === 'venta_foto_guardar'));
    ok('y la cola queda vacía (no se reintenta para siempre)', cola(s).length === 0);
    const env = n.llamadas.find(l => l.fn === 'venta_guardar');
    ok('lo de la cola (_nueva, _envios) no viaja a la RPC',
       env && !('_nueva' in env.cuerpo) && !('_envios' in env.cuerpo), env && Object.keys(env.cuerpo).join(','));
  }
}
{
  // Un REINTENTO que vuelve «duplicada» es la nuestra: no se dice nada
  const n = red(fn => fn === 'venta_guardar' ? { ok:true, duplicada:true } : undefined);
  const enCola = [{ p_store:'1217', p_serie: MATEPAD, p_captura_id:'iviejo', p_fecha:'1/1/2026',
                    _nueva:true, _envios:1 }];
  const s = arrancar({ fetch: n.fetch, ls: { [PRE + '_sb_pend']: JSON.stringify(enCola) } });
  if(!s.err){
    await esperar();
    ok('un reintento «duplicada» no avisa', !aviso(s));
    ok('y sale de la cola', cola(s).length === 0);
  }
}
{
  // Y una venta normal sube su foto, sin aviso
  const n = red(fn => fn === 'venta_guardar' ? { ok:true, id: 7 }
                    : fn === 'venta_foto_guardar' ? { ok:true } : undefined);
  const s = arrancar({ fetch: n.fetch });
  if(!s.err){
    leer(s, `lastPhoto = Promise.resolve('data:image/jpeg;base64,AAAA');`);
    llenar(s, FREEBUDS, '1', DESC_FB, '3299');
    s.el('btnAdd').onclick();
    s.caja.finalizarVenta(false);
    await esperar();
    ok('venta normal: sin aviso', !aviso(s));
    const f = n.llamadas.find(l => l.fn === 'venta_foto_guardar');
    ok('y su foto sube con su captura', f && f.cuerpo.p_imagen_b64 === 'AAAA', f && JSON.stringify(f.cuerpo).slice(0, 120));
  }
}

/* ── 4 · La lupa: la respuesta tardía no pinta en otra ventana ─────────── */
{
  const pend = {};
  const n = red((fn, c) => fn === 'venta_foto_leer'
    ? new Promise(r => { pend[c.p_captura_id] = r; }) : undefined);
  const s = arrancar({ fetch: n.fetch });
  if(!s.err){
    const a = s.caja.verFoto('iA', 'SERIE-A');
    const b = s.caja.verFoto('iB', 'SERIE-B');
    await esperar();
    pend.iB({ ok:false, error:'sin foto' });
    await b;
    s.el('fotoCuerpo').textContent = 'VENTANA-B';
    pend.iA({ ok:false, error:'respuesta de A' });
    await a;
    ok('la respuesta de A no pinta en la ventana de B', s.el('fotoCuerpo').textContent === 'VENTANA-B',
       s.el('fotoCuerpo').textContent);
  }
}

if(fallos.length){
  console.log('captura_foto_serie: ' + fallos.length + ' fallo(s)');
  fallos.forEach(f => console.log('  - ' + f));
  process.exit(1);
}
console.log('captura_foto_serie: foto, serie y venta del mismo equipo (' + PRE + ')');
})().catch(e => { console.log('captura_foto_serie: reventó · ' + (e && e.stack || e)); process.exit(1); });
