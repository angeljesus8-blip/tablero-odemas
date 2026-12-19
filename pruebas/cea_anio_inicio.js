/* ============================================================
   Una vigencia con el año escrito en las DOS fechas
   ============================================================
   18-dic-2026. Corre en cada commit desde `verificar.py`.

   CEA HUAWEI 326 PROMOCIONES DICIEMBRE 2026 - ENERO 2027 2DO BLOQUE:
     «Vigencia: del 11 de diciembre de 2026 al 6 de enero de 2027.»
   El lector sólo aceptaba el año al final: las 38 promos salían sin fecha
   de fin y el botón de subir se quedaba apagado.

   La muestra son los fragmentos del PDF real, sin firmas ni Docusign.
   ⚠️ Sacada con pdf.js 6.5.438, no con la 3.11.174 que carga admin.html.
   ============================================================ */
'use strict';
const fs = require('fs'), path = require('path');
const admin = fs.readFileSync(path.join(__dirname, '..', 'admin.html'), 'utf8');
const items = JSON.parse(fs.readFileSync(path.join(__dirname, 'cea', 'cea326_items.json'), 'utf8'));
const { crearEntorno } = require('./dom.js');
const fallos = [];
const ok = (t, c, extra) => { if(!c) fallos.push(t + (extra !== undefined ? ' -> ' + JSON.stringify(extra) : '')); };
const ent = crearEntorno({
  html: admin, ruta: '/t/admin.html',
  ls: { odemas_store: JSON.stringify({ store_id:'9999', nombre:'Tienda Demo', gas_token:'t', vendedores:[] }),
        odemas_role: 'gerente' }
});
if(ent.err){ console.log('cea año de inicio: admin.html no cargó -> ' + ent.err); process.exit(1); }
const vig = s => JSON.parse(ent.correr('JSON.stringify(_ceaVigencia(' + JSON.stringify(s) + '))'));

(async () => {
  [['Vigencia: del 11 de diciembre de 2026 al 6 de enero de 2027.', '2026-12-11', '2027-01-06'],
   ['Vigencia: del 11 de diciembre del 2026 al 6 de enero del 2027', '2026-12-11', '2027-01-06'],
   ['Vigencia: 1 1 de diciembre de 202 6 al 6 de enero de 20 27', '2026-12-11', '2027-01-06'],
   ['Vigencia: del 3 de marzo de 2027 al 15 de marzo de 2027', '2027-03-03', '2027-03-15'],
   ['Vigencia: del 11 de diciembre al 6 de enero de 2027', '2026-12-11', '2027-01-06']
  ].forEach(c => { const v = vig(c[0]); ok(c[0], v.d1 === c[1] && v.d2 === c[2], [v.d1, v.d2]); });

  ent.caja.__items = items;
  ent.correr('_ceaItemsPDF = async function(){ return __items; }');
  const t = await ent.correr('_ceaTablaPDF({ name: "CEA_HUAWEI_326.pdf" })');
  const rows = t.rows || [];
  ok('CEA 326 · 38 SKU', rows.length === 38, rows.length);
  ok('CEA 326 · todos del 11-dic-2026 al 6-ene-2027', rows.every(r => r.d1 === '2026-12-11' && r.d2 === '2027-01-06'));
  ok('CEA 326 · todos con precio regular y promo', rows.every(r => r.pr && r.pp));
  ok('CEA 326 · sin dudas del lector', t.revision.length === 0, t.revision);
  const gt7 = rows.find(r => r.sku === '100312669') || {};
  ok('CEA 326 · GT7 46 mm $6,999 → $4,499', gt7.pr === '6,999.00' && gt7.pp === '4,499.00', [gt7.pr, gt7.pp]);

  const pantalla = async r => {
    ent.correr('parsePromosPDF = async function(){ return ' + JSON.stringify(r) + '; };');
    await ent.el('filePromos').onchange({ target: { files: [{ name: 'CEA_326.pdf' }] } });
    return ent.el('btnPromos').disabled;
  };
  ok('pantalla · el botón se arma solo', await pantalla(t) === false);

  /* Un año de dedo en el fin: las fechas quedan al revés y la pantalla frena,
     en vez de suponer un inicio un año antes y guardarlas vencidas. */
  const m = vig('Vigencia: del 11 de diciembre de 2026 al 6 de enero de 2026');
  ok('año de fin equivocado · respeta el inicio escrito', m.d1 === '2026-12-11' && m.d2 === '2026-01-06', [m.d1, m.d2]);
  const mal = Object.assign({}, t, { rows: rows.map(r => Object.assign({}, r, { d1: m.d1, d2: m.d2 })) });
  ok('año de fin equivocado · el botón queda apagado', await pantalla(mal) === true);

  if(fallos.length){
    console.log('cea año de inicio: ' + fallos.length + ' fallo(s)');
    fallos.forEach(f => console.log('   · ' + f));
    process.exit(1);
  }
  console.log('cea año de inicio: las 38 del CEA 326 vencen el 6-ene-2027, con el año escrito en las dos fechas');
})().catch(e => { console.log('cea año de inicio: la prueba reventó -> ' + (e && e.stack)); process.exit(1); });
