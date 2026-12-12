/* ============================================================
   Un CEA con VARIAS vigencias
   ============================================================
   11-dic-2026. Corre en cada commit desde `verificar.py`.

   CEA HUAWEI 318 PROMOCIONES DICIEMBRE 2026 (2-dic-2026): tres tablas, cada
   una con su «Vigencia:» encima.

     Vigencia: del 2 al 10 de diciembre del 2026   → 18 relojes
     Vigencia: del 2 al 24 de diciembre del 2024   → MateBook D16
     Vigencia: del 2 al 26 de diciembre del 2024   → 5 Watch 5 / Watch Kid

   El lector tomaba la PRIMERA y se la pegaba a los 24: el MateBook y los
   Watch 5 vencían el 10 y desde el 11 la app los cobraba a precio regular.
   Y los bloques 2 y 3 dicen 2024 en un CEA de 2026: guardado así, vencido.

   La muestra `cea/cea318_items.json` son los fragmentos de las páginas 1 y 2
   del PDF real, sacados con la MISMA pdf.js que carga admin.html (3.11.174),
   SIN la hoja de firmas (nombres) ni la línea del Docusign.

   Lo que se exige:
     1. cada SKU con la vigencia de su bloque, y los precios intactos;
     2. el año de dedo se corrige al del documento y se AVISA;
     3. la vigencia que cruza de mes (y de año) sale en orden;
     4. la pantalla no deja que una fecha escrita a mano aplaste los bloques.
   ============================================================ */
'use strict';
const fs = require('fs'), path = require('path');
const raiz = path.join(__dirname, '..');
const admin = fs.readFileSync(path.join(raiz, 'admin.html'), 'utf8');
const items = JSON.parse(fs.readFileSync(path.join(__dirname, 'cea', 'cea318_items.json'), 'utf8'));
const { crearEntorno } = require('./dom.js');

const fallos = [];
const ok = (t, c, extra) => { if(!c) fallos.push(t + (extra !== undefined ? ' -> ' + JSON.stringify(extra) : '')); };

const ent = crearEntorno({
  html: admin, ruta: '/t/admin.html',
  ls: { odemas_store: JSON.stringify({ store_id:'9999', nombre:'Tienda Demo', gas_token:'t', vendedores:[] }),
        odemas_role: 'gerente' }
});
if(ent.err){ console.log('cea varias vigencias: admin.html no cargó -> ' + ent.err); process.exit(1); }

const BLOQUE2 = ['100279926'];
const BLOQUE3 = ['100259491', '100283319', '100259466', '100074509', '100074525'];

(async () => {
  ent.caja.__items = items;
  ent.correr('_ceaItemsPDF = async function(){ return __items; }');
  const t = await ent.correr('_ceaTablaPDF({ name: "CEA_HUAWEI_318_PROMOCIONES_DICIEMBRE_2026.pdf" })');
  const rows = (t && t.rows) || [];
  const de = sku => rows.find(r => r.sku === sku) || {};

  /* 1 · Cada SKU con la de su bloque */
  ok('CEA 318 · trae sus 24 SKU', rows.length === 24, rows.length);
  ok('CEA 318 · se reconocen 3 vigencias', t && t.vigencias && t.vigencias.length === 3, t && t.vigencias);
  const b1 = rows.filter(r => BLOQUE2.indexOf(r.sku) < 0 && BLOQUE3.indexOf(r.sku) < 0);
  ok('CEA 318 · bloque 1: 18 SKU', b1.length === 18, b1.length);
  b1.forEach(r => ok('CEA 318 · ' + r.sku + ' del 2 al 10-dic', r.d1 === '2026-12-02' && r.d2 === '2026-12-10', [r.d1, r.d2]));
  BLOQUE2.forEach(s => ok('CEA 318 · ' + s + ' (MateBook) hasta el 24-dic-2026',
    de(s).d1 === '2026-12-02' && de(s).d2 === '2026-12-24', [de(s).d1, de(s).d2]));
  BLOQUE3.forEach(s => ok('CEA 318 · ' + s + ' (Watch 5/Kid) hasta el 26-dic-2026',
    de(s).d1 === '2026-12-02' && de(s).d2 === '2026-12-26', [de(s).d1, de(s).d2]));
  ok('CEA 318 · MateBook $22,999 → $17,999', de('100279926').pr === '22,999.00' && de('100279926').pp === '17,999.00',
     [de('100279926').pr, de('100279926').pp]);
  ok('CEA 318 · Watch Kid RS $3,490 → $2,290', de('100074509').pr === '3,490.00' && de('100074509').pp === '2,290.00',
     [de('100074509').pr, de('100074509').pp]);
  ok('CEA 318 · GT6 sigue EOL', de('100274914').est === 'EOL', de('100274914').est);
  /* «Descontinuado» es EOL (gerente, 11-dic-2026). No toca el seguro: eso lo
     lleva la pieza de exhibición en `eol`, no el estatus de la promo. */
  BLOQUE3.forEach(s => ok('CEA 318 · ' + s + ' «Descontinuado» se lee EOL', de(s).est === 'EOL', de(s).est));
  ok('CEA 318 · los 18 activos del bloque 1 siguen activos',
     b1.filter(r => r.sku !== '100274914').every(r => r.est === 'Activo'));

  /* 2 · El año de dedo se corrige y se dice */
  const av = (t && t.avisos) || [];
  ok('CEA 318 · dos avisos de año (bloques 2 y 3)', av.length === 2, av);
  ok('CEA 318 · el aviso cita lo que dice el papel', av.every(a => /2024/.test(a) && /2026/.test(a)), av);

  /* 3 · Cruce de mes y de año, y un CEA de una vigencia queda igual */
  const vig = s => JSON.parse(ent.correr('JSON.stringify(_ceaVigencia(' + JSON.stringify(s) + '))'));
  const x = vig('Vigencia: del 28 de noviembre al 5 de diciembre de 2026.');
  ok('cruce de mes · 28-nov al 5-dic', x.d1 === '2026-11-28' && x.d2 === '2026-12-05', [x.d1, x.d2]);
  const y = vig('Vigencia: 28 de diciembre al 4 de enero de 2027');
  ok('cruce de año · 28-dic-2026 al 4-ene-2027', y.d1 === '2026-12-28' && y.d2 === '2027-01-04', [y.d1, y.d2]);
  const z = vig('Vigencia: 9 al 3 0 de septiembre de 202 6 .');
  ok('una vigencia partida por pdf.js sigue leyéndose', z.d1 === '2026-09-09' && z.d2 === '2026-09-30', [z.d1, z.d2]);
  const fd = ent.correr('_ceaFechaDoc("Docusign Envelope ID: 00000000-0000-0000-0000-000000005F23 2 de diciembre de 2026 Comunicación")');
  ok('fecha del documento · con el ID del Docusign delante (texto real del 318)', fd === '2026-12-02', fd);
  /* Lo que sí cuida la guarda: un día PEGADO a otra cifra («…5F232 de») no se lee como día 32. */
  const pegado = ent.correr('_ceaFechaDoc("ID 00000000-0000-0000-0000-000000005F232 de diciembre de 2026")');
  ok('fecha del documento · un día pegado a otra cifra no se lee (sería día 32)', pegado === '', pegado);
  const nada = ent.correr('JSON.stringify(_ceaCorrigeAnio({d1:"2026-09-07",d2:"2026-09-30",vig:"7 al 30 de septiembre 2026"},"2026-09-05"))');
  ok('un año correcto no se toca', nada === 'null', nada);

  /* 4 · La pantalla */
  ent.correr('parsePromosPDF = async function(){ return ' + JSON.stringify(t) + '; };');
  await Promise.resolve(ent.el('filePromos').onchange({ target: { files: [{ name: 'CEA_318.pdf' }] } }));
  /* El año corregido es una duda del lector: el botón espera la casilla. */
  ok('pantalla · con el año corregido, el botón espera «Ya lo comparé»', ent.el('btnPromos').disabled === true);
  ent.el('revOkPromos').checked = true;
  ent.correr('_vigPromosPintar()');
  ok('pantalla · marcada la casilla, el botón se arma (todas traen fecha)', ent.el('btnPromos').disabled === false);
  ok('pantalla · los campos no precargan una vigencia como si fuera de todos',
     !ent.el('vigD1Promos').value && !ent.el('vigD2Promos').value,
     [ent.el('vigD1Promos').value, ent.el('vigD2Promos').value]);
  const fph = (ent.htmlDe('fphPromos') || '');
  ok('pantalla · enseña las 3 vigencias con sus SKU', /3 vigencias/.test(fph) && /18 SKU/.test(fph) && /5 SKU/.test(fph), fph.slice(0, 200));
  ok('pantalla · el aviso del año está a la vista, en la revisión', /2024/.test(ent.htmlDe('revPromos') || ''),
     (ent.htmlDe('revPromos') || '').slice(0, 160));

  /* Aunque el gerente escriba una fecha, no aplasta los bloques. */
  ent.el('vigD1Promos').value = '2026-12-02';
  ent.el('vigD2Promos').value = '2026-12-10';
  ent.correr('vigPromosTocada=true; _vigPromosPintar();');
  let enviado = null;
  ent.caja.__capturar = f => { enviado = f; };
  ent.correr('sbCargaAdmin = async function(fn, args){ __capturar(JSON.parse(JSON.stringify(args.p_filas))); return {ok:true, promos:24, sin_fecha:0, precio_invalido:0}; };');
  await Promise.resolve(ent.correr('subirPromos()'));
  const env = enviado || [];
  const mb = env.find(r => r.sku === '100279926') || {};
  ok('subida · se mandan las 24', env.length === 24, env.length);
  ok('subida · con fecha a mano, el MateBook sigue hasta el 24', mb.d2 === '2026-12-24', mb.d2);
  ok('subida · los Watch 5 siguen hasta el 26',
     env.filter(r => BLOQUE3.indexOf(r.sku) >= 0).every(r => r.d2 === '2026-12-26'));
  ok('subida · no viaja el texto de pantalla a la nube', env.every(r => !('vigTxt' in r)));

  if(fallos.length){
    console.log('cea varias vigencias: ' + fallos.length + ' fallo(s)');
    fallos.forEach(f => console.log('   · ' + f));
    process.exit(1);
  }
  console.log('cea varias vigencias: cada SKU del CEA 318 con la vigencia de su bloque, y el 2024 de dedo avisado');
})().catch(e => { console.log('cea varias vigencias: la prueba reventó -> ' + (e && e.stack)); process.exit(1); });
