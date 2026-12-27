/* ============================================================
   Horario: Ley Silla calculada desde entrada y comida (sin empalmes)
   ============================================================
   Corre en cada commit desde `verificar.py`.

   Misma regla que la 1217, aplicada a la versión multi-tienda de horarios.html:
     - 10 min cada 2.5 h contadas desde la entrada del asesor.
     - La cuenta vuelve a empezar al inicio de su comida.
     - Si un descanso tocaría su comida (o no termina antes), se omite.
     - No se pone un descanso que empiece a menos de 30 min de la salida.
     - Máximo 3 descansos (ls1, ls2, ls3); solo asesores.
     - Comidas normales sin cambio; tabla, tarjeta y Excel oficial coinciden.

   Datos inventados a propósito: este repo es público.
   ============================================================ */
'use strict';
process.env.TZ = 'America/Mexico_City';
const fs = require('fs'), path = require('path');
const ruta = process.env.HORARIO_HTML || path.join(__dirname, '..', 'horarios.html');
const html = fs.readFileSync(ruta, 'utf8');
const { crearEntorno } = require('./dom.js');

const SUPABASE_FALSO = { createClient: () => ({
  auth: { getSession: async () => ({ data:{ session:null } }), signOut: async () => ({}) },
  from: () => ({ select(){ return this; }, eq(){ return this; }, maybeSingle: async () => ({ data:null }),
                 upsert: async () => ({ error:null }) }),
  rpc: async () => ({ data:null }) }) };

function equipoCon(nAs, { hOpen = 10, hClose = 21 } = {}) {
  const NOMS = [
    { key:'A1', nombre:'CARO ASESORA',  cargo:'Asesor', emp:'900003', descFijo:3 },
    { key:'A2', nombre:'DANI ASESOR',   cargo:'Asesor', emp:'900004', descFijo:1 },
    { key:'A3', nombre:'ELENA ASESORA', cargo:'Asesor', emp:'900005', descFijo:2 },
    { key:'A4', nombre:'LUIS ASESOR',   cargo:'Asesor', emp:'900006', descFijo:4 },
  ];
  const gerentes = [
    { key:'G1', nombre:'ANA GERENTE', cargo:'Gerente de Tienda', emp:'900001', descFijo:5 },
    { key:'G2', nombre:'BENI SUBGER', cargo:'Subgerente',        emp:'900002', descFijo:4 },
  ];
  return { horaApertura: hOpen, horaCierre: hClose, gerentes, asesores: NOMS.slice(0, nAs) };
}

const aMin = hm => { const [h, m] = hm.split(':').map(Number); return h * 60 + m; };
const rango = s => {
  const m = /(\d{1,2}:\d{2})\s*(?:–|-|a)\s*(\d{1,2}:\d{2})/.exec(String(s || ''));
  return m ? [aMin(m[1]), aMin(m[2])] : null;
};

function mockExcelJS() {
  const hojas = {};
  class Worksheet {
    constructor(nombre) {
      this.nombre = nombre; this.celdas = {}; this.merges = []; this.columns = []; this._rows = {};
    }
    getColumn(n) { return { letter: String.fromCharCode(64 + n) }; }
    mergeCells(r) { this.merges.push(r); }
    getRow(n) { return this._rows[n] || (this._rows[n] = {}); }
    getCell(a, b) {
      const k = b !== undefined ? `${String.fromCharCode(64 + b)}${a}` : a;
      return this.celdas[k] || (this.celdas[k] = { value: null });
    }
    addImage() { return 1; }
  }
  class Workbook {
    constructor() { this.xlsx = { writeBuffer: async () => new Uint8Array(0) }; }
    addWorksheet(n) { const ws = new Worksheet(n); hojas[n] = ws; return ws; }
    addImage() { return 1; }
  }
  return { ExcelJS: { Workbook }, hojas };
}

const fallos = [];
const ok = (cond, msg) => { if (!cond) fallos.push(msg); };

(async () => {
  const { ExcelJS, hojas } = mockExcelJS();
  const ent = crearEntorno({ html, ruta:'/tablero-odemas/horarios.html',
    extras:{ supabase: SUPABASE_FALSO, ExcelJS } });
  if (ent.err) { console.log('horario silla comida (odemas): la página se cae al cargar -> ' + ent.err); process.exit(1); }
  const R = c => ent.correr(c);
  R('aplicarEquipo(' + JSON.stringify(equipoCon(2)) + ');');

  // ── 1 · Ejemplos obligatorios ──
  const lsDe = (turno, d, com) => R(`infoTurno('A1', ${JSON.stringify(turno)}, ${d}, ${JSON.stringify(com)})`);

  // Ejemplo textual de Ángel: entra 10:00, come 13:00 → 12:30, 15:30 y 18:00
  const ej1 = lsDe('apertura_10', 2, 'Com. 13:00 a 14:00');
  ok(ej1.ls1 === '12:30 a 12:40' && ej1.ls2 === '15:30 a 15:40' && ej1.ls3 === '18:00 a 18:10',
     'ejemplo Ángel (10–19, come 13:00): ' + JSON.stringify([ej1.ls1, ej1.ls2, ej1.ls3]));

  // Turno 12:30–21:00, come 14:00 → 16:30 y 19:00
  const ej2 = lsDe('cierre', 2, 'Com. 14:00 a 15:00');
  ok(ej2.ls1 === '16:30 a 16:40' && ej2.ls2 === '19:00 a 19:10' && ej2.ls3 === '',
     'ejemplo 12:30–21:00, come 14:00: ' + JSON.stringify([ej2.ls1, ej2.ls2, ej2.ls3]));

  // Turno 11:00–20:00, come 14:00 → 13:30, 16:30 y 19:00
  const ej4 = lsDe('apertura', 2, 'Com. 14:00 a 15:00');
  ok(ej4.ls1 === '13:30 a 13:40' && ej4.ls2 === '16:30 a 16:40' && ej4.ls3 === '19:00 a 19:10',
     'ejemplo 11:00–20:00, come 14:00: ' + JSON.stringify([ej4.ls1, ej4.ls2, ej4.ls3]));

  // Turno 13:30–22:00, come 16:00 → 18:30 y 21:00 (tienda con cierre 22:00)
  R('aplicarEquipo(' + JSON.stringify(equipoCon(2, { hClose: 22 })) + ');');
  const ej3 = lsDe('cierre', 2, 'Com. 16:00 a 17:00');
  ok(ej3.ls1 === '18:30 a 18:40' && ej3.ls2 === '21:00 a 21:10' && ej3.ls3 === '',
     'ejemplo 13:30–22:00, come 16:00: ' + JSON.stringify([ej3.ls1, ej3.ls2, ej3.ls3]));

  // Sin comida y comida antes de entrada
  R('aplicarEquipo(' + JSON.stringify(equipoCon(2, { hClose: 23 })) + ');');
  const comAntes = lsDe('cierre', 2, 'Com. 14:00 a 15:00');
  ok(comAntes.ls1 === '17:00 a 17:10' && comAntes.ls2 === '19:30 a 19:40' && comAntes.ls3 === '22:00 a 22:10',
     'comida antes de entrada (14:30–23:00, come 14:00): ' + JSON.stringify([comAntes.ls1, comAntes.ls2, comAntes.ls3]));

  // Permiso, capacitación, descanso y gerencia: sin Ley Silla
  for (const t of ['descanso', 'vacante', 'ausente', 'permiso', 'capacitacion']) {
    const inf = lsDe(t, 2, 'Com. 14:00 a 15:00');
    ok(!inf.ls1 && !inf.ls2 && !inf.ls3, `${t} no debe llevar Ley Silla`);
  }
  const infGer = R(`infoTurno('G1', 'apertura', 2, 'Com. 13:00 a 14:00')`);
  ok(!infGer.ls1 && !infGer.ls2 && !infGer.ls3, 'gerente no debe llevar Ley Silla');

  // ── 2 · Combinaciones: 2, 3 y 4 asesores × cierres 21, 22 y 23 ──
  for (const hClose of [21, 22, 23]) {
    for (const nAs of [2, 3, 4]) {
      R('aplicarEquipo(' + JSON.stringify(equipoCon(nAs, { hClose })) + ');');
      const dias = R(`generarSemana(40, {}, {})`);
      dias[3].A1 = 'apertura_10';
      const comidas = R(`calcularComidas(${JSON.stringify(dias)})`);
      const leySilla = R(`typeof calcularLeySilla === 'function' ? calcularLeySilla(${JSON.stringify(dias)}, ${JSON.stringify(comidas)}) : new Array(7).fill({})`);
      const ases = R('ASESORES');
      for (let d = 0; d < 7; d++) {
        for (const p of ases) {
          const t = dias[d][p];
          if (!t || ['descanso','vacante','ausente','permiso','capacitacion'].includes(t)) continue;
          const inf = R(`infoTurno(${JSON.stringify(p)}, ${JSON.stringify(t)}, ${d}, ${JSON.stringify(leySilla[d][p])})`);
          const [entM, salM] = rango(inf.label);
          const co = rango(comidas[d][p]);
          const ls = [inf.ls1, inf.ls2, inf.ls3].filter(Boolean).map(rango);
          ok(ls.length <= 3, `odemas/${hClose}/${nAs}as d=${d} ${p}: más de 3 descansos`);
          for (let i = 0; i < ls.length; i++) {
            const [a, b] = ls[i];
            ok(b - a === 10 && a >= entM && b <= salM && a <= salM - 30,
               `odemas/${hClose}/${nAs}as d=${d} ${p}: descanso inválido [${a},${b}] en [${entM},${salM}]`);
            if (co) ok(!(a < co[1] && b > co[0]),
               `odemas/${hClose}/${nAs}as d=${d} ${p}: empalme con SU comida [${a},${b}] vs [${co[0]},${co[1]}]`);
          }
          const evs = [entM, ...ls.map(r => r[0])];
          if (co && co[0] > entM && co[0] < salM) evs.push(co[0]);
          evs.sort((a, b) => a - b);
          for (let i = 0; i < evs.length - 1; i++) {
            ok(evs[i + 1] - evs[i] <= 150,
               `odemas/${hClose}/${nAs}as d=${d} ${p}: brecha ${evs[i + 1] - evs[i]} min > 150`);
          }
        }
      }
    }
  }

  // ── 3 · Comidas normales sin cambio ──
  R('aplicarEquipo(' + JSON.stringify(equipoCon(3)) + ');');
  const dNorm = new Array(7).fill(null).map(() => ({ G1:'apertura', G2:'cierre', A1:'apertura_10', A2:'apertura', A3:'cierre' }));
  const cNorm = R(`calcularComidas(${JSON.stringify(dNorm)})`);
  ok(cNorm[0].G1 === 'Com. 13:00 a 14:00' && cNorm[0].A1 === 'Com. 14:00 a 15:00'
     && cNorm[0].A2 === 'Com. 15:00 a 16:00' && cNorm[0].G2 === 'Com. 16:00 a 17:00'
     && cNorm[0].A3 === 'Com. 17:00 a 18:00',
     'comidas normales cambiaron: ' + JSON.stringify(cNorm[0]));

  // ── 3b · Nadie come antes de cumplir 1 h de haber entrado (26-dic-2026) ──
  // Con cierre 22 o 23, y con el compensado de gerencia que entra 14:30, la
  // comida caía antes de la entrada o recién llegados.
  for (const hClose of [21, 22, 23]) {
    R('aplicarEquipo(' + JSON.stringify(equipoCon(2, { hClose })) + ');');
    const et = 'odemas/' + hClose, arg = '';
    const casos = [
      { G1:'apertura', G2:'cierre',   A1:'cierre', A2:'cierre' },
      { G1:'apertura', G2:'descanso', A1:'cierre', A2:'cierre' },
      { G1:'apertura', G2:'cierre',   A1:'cierre', A2:'descanso' },
      { G1:'doble',    G2:'descanso', A1:'cierre', A2:'descanso' },
      { G1:'comp_apertura', G2:'comp_cierre', A1:'cierre',   A2:'descanso' },
      { G1:'comp_apertura', G2:'comp_cierre', A1:'descanso', A2:'descanso' },
    ];
    for (const dia of casos) {
      const co = R('calcularComidas(' + JSON.stringify(new Array(7).fill(dia)) + arg + ')')[0];
      const gente = Object.keys(dia).filter(p => dia[p] !== 'descanso').map(p => ({ p, co: rango(co[p]),
        sh: rango(R('infoTurno(' + JSON.stringify(p) + ', ' + JSON.stringify(dia[p]) + ', 0' + arg + ')').label) }));
      const txt = et + ' ' + JSON.stringify(dia) + ' → ' + JSON.stringify(co);
      for (const g of gente) {
        ok(!!g.co && g.co[0] >= g.sh[0] + 60 && g.co[1] <= g.sh[1], 'comida de ' + g.p + ' fuera de lugar: ' + txt);
      }
      ok(new Set(gente.map(g => g.co && g.co[0])).size === gente.length, 'dos comen a la misma hora: ' + txt);
    }
  }

  // ── 4 · Consistencia: tabla, tarjeta y Excel oficial ──
  R('aplicarEquipo(' + JSON.stringify(equipoCon(2)) + ');');
  R(`fijarSesion({ store_id:"9999", nombre:"Prueba" }, { puedeEditar:true });`);
  const d3 = new Array(7).fill(null).map(() => ({ G1:'cierre', G2:'descanso', A1:'apertura_10', A2:'cierre' }));
  R(`_diasActuales = ${JSON.stringify(d3)};
     renderTabla(_semana, _domingo, _diasActuales, calcularComidas(_diasActuales));`);
  const tabla = ent.htmlDe('cuerpo');
  const movil = ent.htmlDe('vista-movil');
  ok(/Ley Silla — Desc\.3/.test(tabla), 'tabla: falta fila «Ley Silla — Desc.3»');
  for (const h of ['12:30 a 12:40', '15:30 a 15:40', '18:00 a 18:10']) {
    ok(tabla.includes(h), `tabla: falta ${h}`);
    ok(movil.includes(h), `tarjeta: falta ${h}`);
  }
  await R(`exportarExcel()`);
  const wsOf = Object.values(hojas).find(w => /^HES /.test(w.nombre));
  ok(!!wsOf, 'Excel: no se creó la hoja oficial');
  if (wsOf) {
    const vals = Object.values(wsOf.celdas).map(c => c.value);
    ok(vals.includes('LEY SILLA -3er. Periodo de  descanso '),
       'Excel oficial: falta «LEY SILLA -3er. Periodo de  descanso »');
    const filaA1 = Object.keys(wsOf.celdas).find(k => /^C\d+$/.test(k) && wsOf.celdas[k].value === 'CARO ASESORA');
    if (filaA1) {
      const r0 = Number(filaA1.slice(1));
      ok(wsOf.celdas[`D${r0+2}`]?.value === '12:30' && wsOf.celdas[`E${r0+2}`]?.value === '12:40'
         && wsOf.celdas[`D${r0+3}`]?.value === '15:30' && wsOf.celdas[`E${r0+3}`]?.value === '15:40'
         && wsOf.celdas[`D${r0+4}`]?.value === '18:00' && wsOf.celdas[`E${r0+4}`]?.value === '18:10',
         'Excel oficial: horas de A1 no cuadran -> '
         + JSON.stringify([wsOf.celdas[`D${r0+2}`]?.value, wsOf.celdas[`D${r0+3}`]?.value, wsOf.celdas[`D${r0+4}`]?.value]));
    }
  }

  if (fallos.length) {
    console.log('horario silla comida (odemas): ' + fallos.length + ' fallo(s)');
    fallos.slice(0, 20).forEach(f => console.log('   · ' + f));
    process.exit(1);
  }
  console.log('horario silla comida (odemas): regla 2.5 h + comida, 2/3/4 asesores, tabla, tarjeta y Excel coinciden');
})().catch(e => { console.log('horario silla comida (odemas): se cayó -> ' + ((e && e.stack) || e)); process.exit(1); });
