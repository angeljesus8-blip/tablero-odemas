// Gobernanza (11-dic-2026): las muestras de pruebas/cea/ se publican con el repo y en Pages.
// Solo puede quedar lo VERDE: renglones de tabla (SKU, descripción, precios, MSI), encabezados,
// fecha del documento, renglones «Vigencia:» y frases «a partir de <fecha>». Prosa interna
// (instrucciones a tiendas, motivos de ajuste, firmas, Docusign) no entra.
// Uso: node pruebas/cea_muestras_verdes.js [carpeta]
const fs = require('fs'), path = require('path');
const dir = process.argv[2] || path.join(__dirname, 'cea');
const MES = /(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)/i;
const PROHIBIDO = /docusign|envelope|equipo de tiendas|atentamente|comunicaci[oó]n en acci[oó]n|dcto|proyectos comerciales|gerente|director|@/i;
const malos = [];
const archivos = fs.readdirSync(dir).filter(f => /^cea\d+_items\.json$/.test(f));
for (const f of archivos) {
  const it = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
  const por = {};
  it.forEach(i => { const k = i.page + ':' + Math.round(i.y / 4); (por[k] ||= []).push(i); });
  for (const g of Object.values(por)) {
    const t = g.sort((a, b) => a.x - b.x).map(i => i.s).join(' ').replace(/\s+/g, ' ').trim();
    if (PROHIBIDO.test(t)) { malos.push(`${f}: «${t.slice(0, 60)}»`); continue; }
    if (!/[a-záéíóúñ]{3,}/.test(t.replace(/MSI/g, '')) || /^\d{9}/.test(t)) continue;   // tabla / encabezado
    if (/^\d{1,2} de [a-záéíóú]+ de \d{4}$/i.test(t)) continue;                       // fecha del documento
    if (/vigen\w*\s*:/i.test(t) || (/a partir de/i.test(t) && MES.test(t))) continue;
    malos.push(`${f}: «${t.slice(0, 60)}»`);
  }
}
if (!archivos.length) { console.log('cea muestras: no encontré muestras en ' + dir); process.exit(1); }
if (malos.length) {
  console.log(`cea muestras: ${malos.length} renglón(es) que no son verdes — se publican con el repo:`);
  malos.slice(0, 10).forEach(m => console.log('  ' + m));
  process.exit(1);
}
console.log(`cea muestras: las ${archivos.length} muestras solo traen tabla, fechas y vigencias (nada de prosa interna)`);
