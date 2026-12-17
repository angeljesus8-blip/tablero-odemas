/* El horario cruza el año sin perder semanas (17-dic-2026).
   La semana se guarda por número, sin año. Con el número ISO, lo publicado en
   diciembre para el 3-ene se guardaba como «54» y en enero se buscaba como «1».
   Nombres inventados a propósito: este repo es público. */
'use strict';
process.env.TZ = 'America/Mexico_City';
const fs = require('fs'), path = require('path');
const html = fs.readFileSync(process.env.HORARIO_HTML || path.join(__dirname, '..', 'horarios.html'), 'utf8');
const { crearEntorno } = require('./dom.js');
const EQUIPO = { horaApertura:10, horaCierre:21,
  gerentes:[ { key:'G1', nombre:'ANA GERENTE', cargo:'Gerente de Tienda', emp:'900001', descFijo:5 },
             { key:'G2', nombre:'BENI SUBGER', cargo:'Subgerente', emp:'900002', descFijo:4 } ],
  asesores:[ { key:'A1', nombre:'CARO ASESORA', cargo:'Asesor', emp:'900003', descFijo:3 },
             { key:'A2', nombre:'DANI ASESOR', cargo:'Asesor', emp:'900004', descFijo:1 } ] };
const reloj = { t:0 };
class RelojDate extends Date { constructor(...a){ a.length ? super(...a) : super(reloj.t); } static now(){ return reloj.t; } }
const SUPABASE_FALSO = { createClient: () => ({
  auth: { getSession: async () => ({ data:{ session:null } }), signOut: async () => ({}) },
  from: () => ({ select(){ return this; }, eq(){ return this; }, maybeSingle: async () => ({ data:null }), upsert: async () => ({ error:null }) }),
  rpc: async () => ({ data:[] }) }) };
const fallos = [];
const ok = (t, c, extra) => { if (!c) fallos.push(t + (extra !== undefined ? ' -> ' + JSON.stringify(extra) : '')); };
function abrir(iso, sesion) {
  reloj.t = new Date(iso).getTime();
  const ent = crearEntorno({ html, ruta:'/tablero-odemas/horarios.html', extras:{ supabase:SUPABASE_FALSO, Date:RelojDate } });
  if (ent.err) throw new Error('la página se cae al cargar: ' + ent.err);
  ent.correr('aplicarEquipo(' + JSON.stringify(EQUIPO) + ');fijarSesion({ store_id:"9999", nombre:"A" }, ' + JSON.stringify(sesion) + ');');
  return ent;
}
const badge = e => e.el('badge-semana').textContent;
const JUE = '2026-12-31T18:00:00Z', GER = { puedeEditar:true }, ASE = { empno:'900003', puesto:'Asesor' };

(async () => {
  // 1 · En diciembre se publica por adelantado la semana del 3 de enero.
  const ent = abrir(JUE, GER);
  ent.correr(`_cache = { historial:{}, excepciones:{ ['semana_' + (_semana + 1)]: { vacaciones:{}, turno_especial:{}, descanso_override:{} } }, semanas_guardadas:{} }; renderSemana();`);
  ok('31-dic es la Semana 53', /Semana 53 /.test(badge(ent)), badge(ent));
  await ent.correr('guardarSemana()');
  ent.correr('navSemana(1)');
  await ent.correr(`(async () => { for (const p in _diasActuales[1]) _diasActuales[1][p] = 'descanso'; await guardarSemana(); renderSemana(); })()`);
  ok('en pantalla dice Semana 1, no 54', /📌 Semana 1 /.test(badge(ent)), badge(ent));
  const guardado = JSON.parse(ent.correr('JSON.stringify(_cache)'));

  // 2 · En enero el equipo ve justo lo que se publicó.
  for (const iso of ['2027-01-02T23:05:00Z', '2027-01-03T16:00:00Z', '2027-01-06T18:00:00Z', '2027-01-09T18:00:00Z']) {
    const e = abrir(iso, ASE);
    // La vista del equipo pinta directo, sin pasar por _diasActuales: se mira lo que recibe la tabla.
    e.correr('var _visto = null; const _rt = renderTabla; renderTabla = function (n, dom, dias) { _visto = { n, dias }; return _rt.apply(this, arguments); };');
    e.correr('mostrarHorarioEquipo(' + JSON.stringify({ equipo:EQUIPO, ...guardado }) + ')');
    const l = JSON.parse(e.correr('JSON.stringify(_visto && _visto.dias[1])'));
    ok(iso + ' el equipo ve lo publicado', l && Object.values(l).every(v => v === 'descanso'), l);
  }

  // 3 · La rotación de la primera semana de enero toma en cuenta la última de diciembre.
  const en = abrir('2027-01-04T18:00:00Z', GER);
  const H = { G1:'', sabado:{ apertura:['G1','A1'], cierre:['G2','A2'] }, domingo:{ apertura:['G1','A1'], cierre:['G2','A2'] } };
  const domingo = h => JSON.parse(en.correr(`JSON.stringify(generarSemana(_semana, ${JSON.stringify({ semana_53: h })}, {})[0])`));
  const a = domingo(H), b = domingo({ sabado:{ apertura:H.sabado.cierre, cierre:H.sabado.apertura }, domingo:{ apertura:H.domingo.cierre, cierre:H.domingo.apertura } });
  ok('quien cerró el domingo anterior ahora abre', a.G2 === 'apertura' && b.G1 === 'apertura', { a, b });

  // 4 · Guardar en enero no borra la semana que se acaba de guardar.
  const claves = JSON.parse(await en.correr(`(async () => { const d = generarSemana(_semana, {}, {});
    _cache = { historial:{}, excepciones:{}, semanas_guardadas:{ semana_1:{ dias:d } } };
    ok1 = !_cache.semanas_guardadas['semana_' + _semana];
    for (let n = 50; n <= 53; n++) _cache.semanas_guardadas['semana_' + n] = { dias:d };
    _diasActuales = d; await guardarSemana(); return JSON.stringify([ok1, Object.keys(_cache.semanas_guardadas)]); })()`.replace('ok1 =', 'const ok1 =')));
  ok('una semana 1 vieja no aparece en enero', claves[0] === true, claves);
  ok('se conserva la recién guardada', claves[1].includes('semana_54') && claves[1].length === 4, claves);

  // 5 · 2026 conserva su número, y hasta 2040 la pantalla dice el número ISO.
  const mal = JSON.parse(en.correr(`(() => { const m = [];
    for (let f = new Date(2025, 11, 28), n = 1; f.getFullYear() < 2041; f.setDate(f.getDate() + 7), n++) {
      const iso = semanaISO(new Date(f.getFullYear(), f.getMonth(), f.getDate() + 1));
      if (semanaCorrida_(f) !== n || numSem_(n) !== iso || (n <= 53 && iso !== n)) m.push(n); }
    return JSON.stringify(m); })()`));
  ok('numeración', mal.length === 0, mal);

  if (fallos.length) { console.log('horario cambio de año:\n  - ' + fallos.join('\n  - ')); process.exit(1); }
  console.log('horario cambio de año: lo publicado en diciembre se ve en enero como Semana 1, con su rotación, y guardar en enero no la borra');
})().catch(e => { console.log('horario cambio de año: se cayó -> ' + (e && e.stack || e)); process.exit(1); });
