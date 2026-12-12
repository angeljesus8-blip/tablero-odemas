/* ============================================================
   Varias promos por SKU — lo que hace Admin (paso 2)
   ============================================================
   11-dic-2026. Corre en cada commit desde `verificar.py`.

   La base ya guarda varias promos por SKU (supabase_promos_historial.sql,
   probado aparte con pruebas/sql_promos_historial.mjs) y en días encimados
   cobra el CEA MÁS NUEVO. Aquí se exige lo de Admin:

     1. el mismo SKU en DOS vigencias de un CEA entra dos veces, cada una con
        la suya; repetido en la MISMA vigencia, una sola (como siempre);
     2. si esas dos vigencias se enciman, la revisión lo dice;
     3. cada renglón viaja con su CEA (número y fecha del documento); un
        Excel, con el nombre del archivo;
     4. antes de subir se cuenta qué pasa con lo ya cargado: el caso del
        gerente (CEA A $17,499 del 23 al 27 y CEA B $18,999 del 24 al 30),
        el CEA viejo subido después, lo cargado sin número, y el mismo CEA;
     5. si la lectura de lo cargado falla, se dice y la subida sigue.
   ============================================================ */
'use strict';
const fs = require('fs'), path = require('path');
const raiz = path.join(__dirname, '..');
const admin = fs.readFileSync(path.join(raiz, 'admin.html'), 'utf8');
const leer = n => JSON.parse(fs.readFileSync(path.join(__dirname, 'cea', n), 'utf8'));
const { crearEntorno } = require('./dom.js');

const fallos = [];
const ok = (t, c, extra) => { if(!c) fallos.push(t + (extra !== undefined ? ' -> ' + JSON.stringify(extra) : '')); };

const ent = crearEntorno({
  html: admin, ruta: '/t/admin.html',
  ls: { odemas_store: JSON.stringify({ store_id:'9999', nombre:'Tienda Demo', gas_token:'t', vendedores:[] }),
        odemas_role: 'gerente' }
});
if(ent.err){ console.log('cea varias promos: admin.html no cargó -> ' + ent.err); process.exit(1); }

/* Copia el renglón de un SKU debajo de todo en la ÚLTIMA página (en el 318,
   la del bloque 3; en el 265, la misma tabla). */
function copiarRenglon(items, sku, dy){
  const ancla = items.find(i => i.s.trim() === sku);
  const mismos = items.filter(i => i.page === ancla.page && Math.abs(i.y - ancla.y) < 3);
  const pag = Math.max(...items.map(i => i.page));
  const fondo = Math.max(...items.filter(i => i.page === pag).map(i => i.y));
  return items.concat(mismos.map(i => Object.assign({}, i, { page: pag, y: fondo + dy + (i.y - ancla.y) })));
}
const leerPDF = async (items, nombre) => {
  ent.caja.__items = items;
  ent.correr('_ceaItemsPDF = async function(){ return __items; }');
  return await ent.correr('_ceaTablaPDF({ name: ' + JSON.stringify(nombre) + ' })');
};

(async () => {
  /* 1 · El MateBook (bloque 2, al 24-dic) copiado al final del bloque 3 (al 26-dic) */
  const MB = '100279926';
  const base318 = leer('cea318_items.json');
  const t0 = await leerPDF(base318, 'CEA_HUAWEI_318.pdf');
  ok('CEA 318 tal cual · 24 renglones', t0.rows.length === 24, t0.rows.length);
  ok('CEA 318 tal cual · sin duda de encime', !(t0.revision || []).some(x => /se enciman/.test(x.txt)), t0.revision);
  ok('CEA 318 · sabe qué CEA es', t0.cea && t0.cea.cea === 'CEA 318' && t0.cea.cea_num === 318, t0.cea);
  ok('CEA 318 · fecha del documento 2-dic-2026', t0.cea && t0.cea.cea_fecha === '2026-12-02', t0.cea);

  const t1 = await leerPDF(copiarRenglon(base318, MB, 18), 'CEA_HUAWEI_318.pdf');
  const mb = t1.rows.filter(r => r.sku === MB);
  ok('dos vigencias · el MateBook entra dos veces', mb.length === 2, mb.map(r => [r.d1, r.d2]));
  ok('dos vigencias · una al 24 y otra al 26', mb.some(r => r.d2 === '2026-12-24') && mb.some(r => r.d2 === '2026-12-26'),
     mb.map(r => r.d2));
  ok('dos vigencias · encimadas: la revisión lo dice',
     (t1.revision || []).some(x => x.sku === MB && /se enciman/.test(x.txt)), t1.revision);
  ok('dos vigencias · lo demás no cambia', t1.rows.length === 25, t1.rows.length);

  /* Repetido dentro de la MISMA vigencia: una sola, como siempre */
  const t2 = await leerPDF(copiarRenglon(copiarRenglon(base318, MB, 18), MB, 36), 'CEA_HUAWEI_318.pdf');
  ok('misma vigencia dos veces · no se duplica', t2.rows.filter(r => r.sku === MB).length === 2,
     t2.rows.filter(r => r.sku === MB).length);
  /* Un CEA de UNA vigencia con un SKU repetido: una sola (CEA 265) */
  const i265 = leer('cea265_items.json');
  const sku265 = (await leerPDF(i265, 'CEA_265.pdf')).rows[0].sku;
  const t3 = await leerPDF(copiarRenglon(i265, sku265, 18), 'CEA_265.pdf');
  ok('una vigencia · el repetido se descarta como antes', t3.rows.filter(r => r.sku === sku265).length === 1,
     t3.rows.filter(r => r.sku === sku265).length);

  /* 3 · Cada renglón viaja con su CEA */
  ent.correr('parsePromosPDF = async function(){ return ' + JSON.stringify(t1) + '; };');
  ent.caja.__rpc = [];
  ent.correr('sb = { rpc: async function(fn, a){ __rpc.push([fn, a]); return { data: [], error: null }; } };');
  await Promise.resolve(ent.el('filePromos').onchange({ target: { files: [{ name: 'CEA_318.pdf' }] } }));
  await new Promise(r => setTimeout(r, 0));
  const llam = ent.caja.__rpc.find(x => x[0] === 'promos_cargadas');
  ok('al leer · pregunta lo ya cargado con la sesión', llam && llam[1].p_store === '9999' && 'p_token' in llam[1], ent.caja.__rpc);
  ent.el('revOkPromos').checked = true;
  ent.correr('_vigPromosPintar()');
  let enviado = null;
  ent.caja.__capturar = f => { enviado = f; };
  ent.correr('sbCargaAdmin = async function(fn, args){ __capturar(JSON.parse(JSON.stringify(args.p_filas))); return {ok:true, promos:25, sin_fecha:0, precio_invalido:0}; };');
  await Promise.resolve(ent.correr('subirPromos()'));
  const env = enviado || [];
  ok('subida · se mandan las 25 (el MateBook dos veces)', env.length === 25 && env.filter(r => r.sku === MB).length === 2, env.length);
  ok('subida · cada renglón con su CEA', env.every(r => r.cea === 'CEA 318' && r.cea_num === 318 && r.cea_fecha === '2026-12-02'),
     env[0] && [env[0].cea, env[0].cea_num, env[0].cea_fecha]);
  ok('subida · el aviso dice con qué nombre quedó', /CEA 318/.test(ent.htmlDe('resPromos') || ''), (ent.htmlDe('resPromos') || '').slice(0, 200));

  /* Excel: sin número de CEA, con el nombre del archivo; un SKU por vigencia */
  ent.caja.XLSX = {
    read: () => ({ SheetNames: ['h'], Sheets: { h: {} } }),
    utils: { sheet_to_json: () => [
      ['SKU', 'DESCRIPCION', 'PRECIO REGULAR', 'PRECIO PROMO', 'INICIO', 'FIN'],
      ['100134054', 'X', '17999', '15499', '2026-12-03', '2026-12-15'],
      ['100134054', 'X', '17999', '12999', '2026-12-20', '2026-12-27'],
      ['100134054', 'X', '17999', '12999', '2026-12-20', '2026-12-27'],
    ] }
  };
  const xl = await ent.correr('parsePromosXLSX({ name: "promos dic.xlsx", arrayBuffer: async () => new ArrayBuffer(0) })');
  ok('Excel · el mismo SKU en dos vigencias entra dos veces, el repetido una', xl.rows.length === 2, xl.rows.map(r => [r.d1, r.d2]));
  ok('Excel · se nombra con el archivo', xl.cea && xl.cea.cea === 'archivo: promos dic.xlsx' && xl.cea.cea_num === null, xl.cea);

  /* 4 · Encimes con lo ya cargado — la regla de la base */
  const enc = (p, cargadas) => JSON.parse(ent.correr('JSON.stringify(_promosEncimes(' + JSON.stringify(p) + ',' + JSON.stringify(cargadas) + '))'));
  const A = { sku: '100134054', producto: 'X', precio_pro: 17499, vigente_desde: '2026-12-23', vigente_hasta: '2026-12-27',
              cea: 'CEA 320', cea_num: 320, cea_fecha: '2026-12-15' };
  const nuevoB = { cea: { cea: 'CEA 325', cea_num: 325, cea_fecha: '2026-12-18' },
                   rows: [{ sku: '100134054', pp: '18999', d1: '2026-12-24', d2: '2026-12-30' }] };
  let e = enc(nuevoB, [A]);
  ok('caso del gerente · se encima del 24 al 27', e.length === 1 && e[0].d1 === '2026-12-24' && e[0].d2 === '2026-12-27', e);
  ok('caso del gerente · gana el más nuevo ($18,999)', e[0] && e[0].ganaNuevo === true, e);
  const viejo = { cea: { cea: 'CEA 310', cea_num: 310, cea_fecha: '2026-12-01' }, rows: nuevoB.rows };
  e = enc(viejo, [A]);
  ok('CEA viejo subido después · sigue mandando el cargado', e.length === 1 && e[0].ganaNuevo === false, e);
  const mismoDia = { cea: { cea: 'CEA 319', cea_num: 319, cea_fecha: '2026-12-15' }, rows: nuevoB.rows };
  ok('mismo día de documento · gana el número más alto', enc(mismoDia, [A])[0].ganaNuevo === false);
  /* Manda la FECHA del documento, no el número: uno con número menor pero
     fechado después gana (y al revés). */
  const numMenorMasNuevo = { cea: { cea: 'CEA 300', cea_num: 300, cea_fecha: '2026-12-20' }, rows: nuevoB.rows };
  ok('fecha antes que número · el de fecha más nueva gana aunque su número sea menor', enc(numMenorMasNuevo, [A])[0].ganaNuevo === true);
  const numMayorMasViejo = { cea: { cea: 'CEA 400', cea_num: 400, cea_fecha: '2026-12-10' }, rows: nuevoB.rows };
  ok('fecha antes que número · el de número mayor pero más viejo pierde', enc(numMayorMasViejo, [A])[0].ganaNuevo === false);
  e = enc(viejo, [Object.assign({}, A, { cea: '', cea_num: null, cea_fecha: null })]);
  ok('lo cargado sin número de CEA · pierde siempre', e.length === 1 && e[0].ganaNuevo === true, e);
  ok('el mismo CEA otra vez · no es encime (se reemplaza)',
     enc({ cea: { cea: 'CEA 320', cea_num: 320, cea_fecha: '2026-12-15' }, rows: nuevoB.rows }, [A]).length === 0);
  ok('sin días en común · nada',
     enc({ cea: nuevoB.cea, rows: [{ sku: '100134054', pp: '1', d1: '2026-12-28', d2: '2026-12-30' }] }, [A]).length === 0);
  ok('otro SKU · nada', enc({ cea: nuevoB.cea, rows: [{ sku: '1', pp: '1', d1: '2026-12-24', d2: '2026-12-30' }] }, [A]).length === 0);

  /* En pantalla: el caso del gerente, contado */
  ent.correr('parsePromosPDF = async function(){ return ' + JSON.stringify(Object.assign({}, nuevoB, {
    rows: [{ sku: '100134054', desc: 'MATEPAD', pr: '19,999.00', pp: '18,999.00', est: 'Activo', msi: '', d1: '2026-12-24', d2: '2026-12-30' }],
    vig: '24 al 30 de diciembre', revision: [] })) + '; };');
  ent.caja.__cargadas = [A];
  ent.correr('sb = { rpc: async function(fn){ return fn === "promos_cargadas" ? { data: __cargadas, error: null } : { data: null, error: null }; } };');
  await Promise.resolve(ent.el('filePromos').onchange({ target: { files: [{ name: 'CEA_325.pdf' }] } }));
  await new Promise(r => setTimeout(r, 0));
  const caja = ent.htmlDe('encPromos') || '';
  ok('pantalla · se ve el encime', ent.el('encPromos').style.display === 'block', ent.el('encPromos').style.display);
  ok('pantalla · dice lo cargado, lo nuevo y qué se cobra',
     /CEA 320/.test(caja) && /17,499/.test(caja) && /18,999/.test(caja) && /24-dic al 27-dic/.test(caja) && /este CEA/.test(caja),
     caja.slice(0, 400));
  ok('pantalla · el encime no apaga el botón', ent.el('btnPromos').disabled === false);

  /* 5 · Si la lectura falla, se dice y no estorba */
  ent.correr('sb = { rpc: async function(){ return { data: null, error: { message: "sin red" } }; } };');
  await Promise.resolve(ent.el('filePromos').onchange({ target: { files: [{ name: 'CEA_325.pdf' }] } }));
  await new Promise(r => setTimeout(r, 0));
  ok('lectura fallida · se dice, a la vista', /No pude revisar/.test(ent.htmlDe('encPromos') || '') && ent.el('encPromos').style.display === 'block',
     [ent.el('encPromos').style.display, ent.htmlDe('encPromos')]);
  ok('lectura fallida · la subida sigue posible', ent.el('btnPromos').disabled === false);

  if(fallos.length){
    console.log('cea varias promos: ' + fallos.length + ' fallo(s)');
    fallos.forEach(f => console.log('   · ' + f));
    process.exit(1);
  }
  console.log('cea varias promos: el mismo SKU en dos vigencias entra dos veces con su CEA, el encime se avisa, y antes de subir se cuenta qué CEA manda en los días encimados');
})().catch(e => { console.log('cea varias promos: la prueba reventó -> ' + (e && e.stack)); process.exit(1); });
