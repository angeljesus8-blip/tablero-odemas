/* ============================================================
   Revisión del lector de CEA: avisar cuando el formato no es el que conoce
   ============================================================
   11-dic-2026. Corre en cada commit desde `verificar.py`.

   El lector de CEA se ha equivocado callado varias veces (257, 265, 269, 273,
   283, 318). `_ceaRevision` no lee mejor: dice DÓNDE dudó, con el SKU, y la
   pantalla no deja subir hasta que alguien marque «Ya lo comparé con el PDF».

   Dos cosas a la vez, y las dos importan igual:
     A. Los 8 CEA reales que se conocen salen SIN dudas (salvo el año de dedo
        del 318). Un aviso que sale siempre deja de leerse.
     B. Cada señal salta con un CEA roto a propósito. Las variantes se hacen
        sobre los fragmentos reales del 318: renombrar una columna, quitar una
        marca de MSI, cruzar dos precios…

   Las muestras `cea/ceaNNN_items.json` son los fragmentos del PDF real con la
   pdf.js 3.11.174 de admin.html, cortados ANTES de «ATENTAMENTE» (sin firmas)
   y sin la línea del Docusign.
   ============================================================ */
'use strict';
const fs = require('fs'), path = require('path');
const raiz = path.join(__dirname, '..');
const admin = fs.readFileSync(path.join(raiz, 'admin.html'), 'utf8');
const muestra = n => JSON.parse(fs.readFileSync(path.join(__dirname, 'cea', 'cea' + n + '_items.json'), 'utf8'));
const { crearEntorno } = require('./dom.js');

const fallos = [];
const ok = (t, c, extra) => { if(!c) fallos.push(t + (extra !== undefined ? ' -> ' + JSON.stringify(extra) : '')); };

const ent = crearEntorno({
  html: admin, ruta: '/t/admin.html',
  ls: { odemas_store: JSON.stringify({ store_id:'9999', nombre:'Tienda Demo', gas_token:'t', vendedores:[] }),
        odemas_role: 'gerente' }
});
if(ent.err){ console.log('cea revisión: admin.html no cargó -> ' + ent.err); process.exit(1); }
ent.correr('_ceaItemsPDF = async function(){ return __items; }');

async function leer(items, nombre){
  ent.caja.__items = items;
  return await ent.correr('_ceaTablaPDF({ name: ' + JSON.stringify(nombre || 'CEA.pdf') + ' })');
}
const NOMBRES = {
  '223': 'CEA HUAWEI 223 PROMOCIONES JUNIO 2026.pdf',
  '265': 'CEA_HUAWEI_265_PROMOCIONES_EOL_SEPTIEMBRE_2026_3ER_BLOQUE.pdf',
  '267': 'CEA_HUAWEI_267_PROMOCIONES_EOL_SEPTIEMBRE_2026_4TO_BLOQUE_-_MEJORA_DE_PRECIOS.pdf',
  '269': 'CEA_HUAWEI_269_LANZAMIENTO_HUAWEI_WATCH_GT_7_Y_GT_7_PRO_2.pdf',
  '273': 'CEA_HUAWEI_273_BAJA_DE_PRECIO_EN_MATEPAD.pdf',
  '282': 'CEA_HUAWEI_282_LANZAMIENTO_HUAWEI_WATCH_D3.pdf',
  '283': 'CEA_HUAWEI_283_ACTIVACIÓN_DE_MATEBOOK_D16.pdf',
  '318': 'CEA_HUAWEI_318_PROMOCIONES_DICIEMBRE_2026.pdf'
};
const FILAS = { '223':114, '265':8, '267':11, '269':11, '273':7, '282':3, '283':1, '318':24 };

/* Variantes del 318. `fila(sku)` = los fragmentos del renglón de ese SKU. */
const base318 = muestra('318');
const copia = () => JSON.parse(JSON.stringify(base318));
function fila(items, sku){
  const s = items.find(i => i.s === sku);
  return items.filter(i => i.page === s.page && Math.abs(i.y - s.y) < 1);
}
const tiene = (t, sku, re) => ((t && t.revision) || []).some(x => x.sku === sku && re.test(x.txt));

(async () => {
  /* ── A · Los 8 reales, sin dudas ─────────────────────────────────────── */
  for(const n of Object.keys(NOMBRES)){
    const t = await leer(muestra(n), NOMBRES[n]);
    ok('CEA ' + n + ' · trae sus ' + FILAS[n] + ' SKU', t && t.rows.length === FILAS[n], t && t.rows.length);
    const rev = (t && t.revision) || [];
    if(n === '318'){
      ok('CEA 318 · solo dos dudas: el año de dedo de los bloques 2 y 3',
         rev.length === 2 && rev.every(x => /2024/.test(x.txt)), rev);
    } else {
      ok('CEA ' + n + ' · sin dudas (un aviso que sale siempre no se lee)', rev.length === 0, rev);
    }
  }

  /* ── B · Cada señal salta ────────────────────────────────────────────── */
  let it, t;

  /* 1 · Un SKU que no entra: su número queda solo, lejos de su renglón. */
  it = copia(); it.find(i => i.s === '100312757').y = 760;
  t = await leer(it, NOMBRES['318']);
  ok('señal 1 · SKU impreso que no entró', tiene(t, '100312757', /no entró/), t.revision);

  /* 2 · Leído sin columnas: el SKU 6 pt ARRIBA de su renglón (abajo quedaría
     solo y sin nada después: eso es la señal 1, no esta). */
  it = copia(); it.find(i => i.s === '100312845').y -= 6;
  t = await leer(it, NOMBRES['318']);
  ok('señal 2 · renglón leído sin columnas', tiene(t, '100312845', /sin columnas/), t.revision);

  /* 3 · Sin precio de promoción. */
  it = copia(); { const f = fila(it, '100312693'); const pp = f.find(i => /^\$/.test(i.s) && i.x > 320); it.splice(it.indexOf(pp), 1); }
  t = await leer(it, NOMBRES['318']);
  ok('señal 3 · sin precio de promoción', tiene(t, '100312693', /promoción/), t.revision);

  /* 4 · Precios cruzados: la promo queda mayor que el regular. */
  it = copia(); { const f = fila(it, '100312669'); const px = f.filter(i => /^\$/.test(i.s)); const a = px[0].s; px[0].s = px[1].s; px[1].s = a; }
  t = await leer(it, NOMBRES['318']);
  ok('señal 4 · precio adivinado', tiene(t, '100312669', /más caro y el más barato/), t.revision);

  /* 5 · Una marca de MSI de menos. */
  it = copia(); { const f = fila(it, '100304263'); const m = f.filter(i => i.s === '✓').pop(); it.splice(it.indexOf(m), 1); }
  t = await leer(it, NOMBRES['318']);
  ok('señal 5 · marcas de MSI que no cuadran', tiene(t, '100304263', /MSI/), t.revision);

  /* 6 · Un estatus que no conoce. */
  it = copia(); fila(it, '100295900').find(i => i.s === 'Activo').s = 'Liquidación';
  t = await leer(it, NOMBRES['318']);
  ok('señal 6 · estatus desconocido', tiene(t, '100295900', /estatus/), t.revision);

  /* 7 · Una columna con nombre nuevo. */
  it = copia(); it.find(i => i.page === 1 && i.s === 'PROMOCIÓN' && i.y < 360).s = 'CUPÓN';
  t = await leer(it, NOMBRES['318']);
  ok('señal 7 · palabra nueva en el encabezado', tiene(t, '', /CUPÓN/), t.revision);

  /* 8 · Una vigencia que no se puede leer («1O» con letra O). */
  it = copia(); it.find(i => i.page === 1 && i.s === 'al 10').s = 'al 1O';
  t = await leer(it, NOMBRES['318']);
  ok('señal 8 · vigencia ilegible', tiene(t, '', /no pude leer esta vigencia/), t.revision);

  /* ── La pantalla ─────────────────────────────────────────────────────── */
  async function pantalla(tt){
    ent.correr('parsePromosPDF = async function(){ return ' + JSON.stringify(tt) + '; };');
    ent.el('revOkPromos').checked = false;
    await Promise.resolve(ent.el('filePromos').onchange({ target: { files: [{ name: 'CEA.pdf' }] } }));
  }
  /* Un CEA limpio: verde, y el botón se arma solo. */
  await pantalla(await leer(muestra('265'), NOMBRES['265']));
  ok('pantalla · CEA limpio en verde', /leí los 8 SKU/.test(ent.htmlDe('revPromos')), ent.htmlDe('revPromos').slice(0, 120));
  ok('pantalla · CEA limpio: el botón se arma solo', ent.el('btnPromos').disabled === false);

  /* Con dudas: ámbar, con el SKU, el renglón marcado, y el botón espera. */
  await pantalla(t = await leer((() => { const x = copia(); fila(x, '100295900').find(i => i.s === 'Activo').s = 'Liquidación'; return x; })(), NOMBRES['318']));
  const rv = ent.htmlDe('revPromos');
  ok('pantalla · con dudas en ámbar y con el SKU', /no pude leer con seguridad/.test(rv) && /100295900/.test(rv), rv.slice(0, 160));
  ok('pantalla · el renglón dudoso se marca en la lista', /100295900[^]*?⚠️/.test(ent.htmlDe('prevListPromos')));
  ok('pantalla · la lista se abre sola', ent.el('detPromos').open === true);
  ok('pantalla · con dudas el botón espera la casilla', ent.el('btnPromos').disabled === true);
  ok('pantalla · y dice por qué', /Ya lo comparé/.test(ent.el('vigNotaPromos').innerHTML || ''));
  ent.el('revOkPromos').checked = true; ent.correr('_vigPromosPintar()');
  ok('pantalla · marcada la casilla, se puede subir', ent.el('btnPromos').disabled === false);

  /* Lo que viene del PDF se escapa: un encabezado con «<» no inyecta HTML.
     En mayúsculas: un renglón con minúsculas ya no cuenta como encabezado. */
  it = copia(); it.find(i => i.page === 1 && i.s === 'PROMOCIÓN' && i.y < 360).s = '<B>X</B>';
  await pantalla(await leer(it, NOMBRES['318']));
  ok('pantalla · el texto del PDF va escapado', !/<B>X<\/B>/.test(ent.htmlDe('revPromos')) && /&lt;B&gt;/.test(ent.htmlDe('revPromos')),
     ent.htmlDe('revPromos').slice(0, 200));

  if(fallos.length){
    console.log('cea revisión: ' + fallos.length + ' fallo(s)');
    fallos.forEach(f => console.log('   · ' + f));
    process.exit(1);
  }
  console.log('cea revisión: los 8 CEA reales salen sin dudas, las 8 señales saltan con un CEA roto, y con dudas no se sube sin «Ya lo comparé»');
})().catch(e => { console.log('cea revisión: la prueba reventó -> ' + (e && e.stack)); process.exit(1); });
