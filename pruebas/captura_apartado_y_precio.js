/* ============================================================
   Modo apartado nunca crea ventas normales; captura exige SKU y precio
   ============================================================
   26-dic-2026. Corre en cada commit desde `verificar.py`.

   Nació de un fallo real en piso (26-dic-2026): al abrir Captura de Series en
   modo apartado (`?apartado=ID&accion=asignar`), el botón «Agregar al reporte»
   se ocultaba, pero pulsar Enter en el campo de serie seguía llamando a
   `$('btnAdd').click()`. Se abría el modal del seguro y se guardaba una venta
   normal con SKU, producto y precio en NULL (y sin ligar la serie al apartado).

   Lo que fija esta prueba (y falla contra el código viejo):
     1. Modo apartado (asignar y entregar): Enter en la serie ejecuta el botón
        del apartado —nunca una venta normal—, una sola vez mientras guarda, y
        no hace nada si el apartado no cargó o falló la carga.
     2. En modo apartado, ningún camino (btnAdd, avisoSerieSigue, finalizarVenta)
        puede abrir el seguro ni encolar una venta normal.
     3. En captura normal, sin SKU o sin precio > 0 no deja abrir el seguro:
        avisa cuál falta y lleva el cursor a ese campo. Un producto nuevo fuera
        del catálogo sí se puede guardar tecleando SKU y precio a mano.
     4. Si la foto lee solo la serie sin el producto, el aviso es ámbar y dice
        que falta el producto; en modo apartado no pide el producto.
     5. En modo apartado no se lee, guarda ni borra el borrador normal.

   Datos inventados: sin nombres ni series reales.
   ============================================================ */
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm');
const html = fs.readFileSync(path.join(__dirname, '..', 'captura_series.html'), 'utf8');
const { scriptsDe, posiciones } = require('./dom.js');

const STORE = { store_id:'9999', nombre:'Tienda Prueba', gas_url:'',
                gas_token:'tok-prueba', vendedores:['Prueba Uno', 'Prueba Dos'] };
const EMP   = { empno:'1', nombre:'Prueba Uno', puesto:'asesor' };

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

function abrir(opciones){
  const o = opciones || {};
  const LS = Object.assign({
    odemas_store: JSON.stringify(STORE),
    odemas_empleado: JSON.stringify(EMP),
    odemas_vend: 'Prueba Uno'
  }, o.ls || {});
  const { posId, posScript } = posiciones(html);
  const els = {};
  const docListeners = {};
  const timers = [];
  let cargando = true;
  let focoEn = null;

  function el(id){
    if(cargando && posId.has(id) && posId.get(id) > posScript) return null;
    if(!els[id]){
      const clases = new Set();
      const listeners = {};
      els[id] = {
        id, style:{}, dataset:{}, value:'', textContent:'', innerHTML:'', className:'',
        children:[], onclick:null, onchange:null, checked:false, disabled:false,
        options:[], selectedOptions:[{ value:'', dataset:{}, textContent:'' }],
        classList:{
          add: c => clases.add(c),
          remove: c => clases.delete(c),
          contains: c => clases.has(c),
          toggle: (c, on) => {
            if(on === undefined){ clases.has(c) ? clases.delete(c) : clases.add(c); }
            else { on ? clases.add(c) : clases.delete(c); }
          }
        },
        _clases: clases,
        querySelectorAll:()=>[], querySelector:()=>null,
        addEventListener(ev, fn){ (listeners[ev] = listeners[ev] || []).push(fn); },
        removeEventListener(){},
        dispatch(ev, dato){ (listeners[ev] || []).forEach(fn => fn(dato || {})); },
        appendChild(){}, insertBefore(){}, closest:()=>null,
        focus(){ focoEn = id; }, blur(){}, remove(){}, scrollIntoView(){},
        click(){ if(this.disabled) return; if(typeof this.onclick === 'function') return this.onclick(); }
      };
    }
    return els[id];
  }

  const caja = {
    console,
    location:{ href:'', search: o.search || '', hash:'', pathname:'/t/captura_series.html',
               replace(){}, reload(){}, assign(){} },
    history:{ replaceState(){}, pushState(){}, back(){} },
    navigator:{ serviceWorker:{ addEventListener(){}, controller:null,
                  ready:{ then(){ return { catch(){} }; } },
                  register(){ return { catch(){}, then(){ return { catch(){} }; } }; } },
                clipboard:{ writeText(){ return Promise.resolve(); } },
                userAgent:'prueba' },
    document:{ getElementById: el, querySelectorAll:()=>[], querySelector:()=>null,
      createElement:()=>el('t' + Math.random()), head: el('head'), body: el('body'),
      readyState:'complete', hidden:false, visibilityState:'visible',
      addEventListener(ev, fn){ (docListeners[ev] = docListeners[ev] || []).push(fn); },
      documentElement: el('html') },
    localStorage:{ getItem: k => (k in LS ? LS[k] : null),
      setItem:(k,v)=>{ LS[k] = String(v); }, removeItem: k => { delete LS[k]; },
      clear(){ for(const k of Object.keys(LS)) delete LS[k]; } },
    sessionStorage:{ getItem:()=>null, setItem(){}, removeItem(){} },
    fetch: o.fetch || (() => Promise.reject(new Error('sin red'))),
    alert:()=>{}, confirm:()=>true, prompt:()=>null,
    setInterval:()=>0, clearInterval:()=>{},
    setTimeout:(f, ms)=>{ timers.push({ f, ms }); return timers.length; },
    clearTimeout:()=>{},
    requestAnimationFrame:(f)=>{ if(typeof f === 'function') f(); return 0; },
    scrollTo:()=>{}, addEventListener:()=>{}, removeEventListener:()=>{},
    AbortController: class { constructor(){ this.signal = {}; } abort(){} },
    Blob: class {}, URL:{ createObjectURL:()=>'', revokeObjectURL:()=>{} },
    XMLHttpRequest: class { open(){} send(){} setRequestHeader(){} },
    Image: class {}, FileReader: class {},
    LECTOR: o.lector || { leerEtiqueta: async () => ({}), claseCodigo: () => '' },
    URLSearchParams, TextEncoder, TextDecoder, Date, JSON, Math, RegExp,
    Promise, Array, Object, String, Number, Boolean, Error, Set, Map,
    isNaN, isFinite, parseFloat, parseInt, encodeURIComponent, decodeURIComponent,
    btoa: s => Buffer.from(s, 'binary').toString('base64'),
    atob: s => Buffer.from(s, 'base64').toString('binary')
  };
  caja.window = caja;
  caja.globalThis = caja;
  vm.createContext(caja);

  let err = null;
  try{ vm.runInContext(scriptsDe(html), caja, { filename:'captura_series.html' }); }
  catch(e){ err = e.message; }
  cargando = false;

  const correr = codigo => vm.runInContext(codigo, caja, { filename:'prueba.js' });
  return {
    err, LS, el, caja, correr, timers,
    foco: () => focoEn,
    limpiarFoco: () => { focoEn = null; },
    enterSerie: () => el('serie').dispatch('keydown', { key:'Enter', preventDefault(){} }),
    ocultarPagina: () => {
      caja.document.hidden = true;
      caja.document.visibilityState = 'hidden';
      (docListeners.visibilitychange || []).forEach(fn => fn({}));
    },
    cola: () => { try{ return JSON.parse(LS.odemas_sb_pend || '[]'); }catch(e){ return []; } },
    seguroAbierto: () => el('modalSeguro').classList.contains('show'),
    toast: () => ({ txt: el('toast').textContent || '', cls: el('toast').className || '' })
  };
}

const esperar = async () => { for(let i = 0; i < 25; i++) await new Promise(r => setImmediate(r)); };
const fallos = [];
const ok = (t, c, extra) => { if(!c) fallos.push(t + (extra !== undefined ? ' -> ' + extra : '')); };

(async function(){

/* ── 1 · El caso real: asignar apartado + Enter en la serie ────────────── */
{
  const n = red(fn => fn === 'apartados_lista'
    ? [{ id:42, sku:'100308512', cliente:'Cliente Prueba', color:'Equipo Prueba', serie:'' }]
    : fn === 'apartado_serie' ? { ok:true } : undefined);
  const s = abrir({ search:'?apartado=42&accion=asignar', fetch: n.fetch });
  ok('modo apartado arranca', !s.err, s.err);
  if(!s.err){
    await esperar();
    ok('btnAdd queda oculto y deshabilitado en modo apartado',
       s.el('btnAdd').style.display === 'none' && s.el('btnAdd').disabled === true);
    s.el('serie').value = 'SERIE-AP-001';
    s.enterSerie();
    await esperar();

    ok('Enter en serie NO abre el modal del seguro', !s.seguroAbierto());
    ok('Enter en serie NO crea _pendingVenta', s.correr('_pendingVenta') === null);
    ok('Enter en serie NO guarda venta normal en items ni en cola',
       s.correr('items.length') === 0 && s.cola().length === 0);
    ok('Enter en serie NO llama a venta_guardar', !n.llamadas.some(l => l.fn === 'venta_guardar'));

    const ap = n.llamadas.filter(l => l.fn === 'apartado_serie');
    ok('Enter en serie llama 1 vez a apartado_serie', ap.length === 1, 'llamadas: ' + ap.length);
    if(ap.length){
      ok('con el id, la serie y el token correctos',
         ap[0].cuerpo.p_id === 42 && ap[0].cuerpo.p_serie === 'SERIE-AP-001' && ap[0].cuerpo.p_token === 'tok-prueba',
         JSON.stringify(ap[0].cuerpo));
    }
  }
}

/* ── 2 · Modo apartado: sin cargar, con fallo y por cualquier camino ───── */
{
  // 2a · Mientras el apartado todavía está cargando: Enter no hace nada
  let soltarLista = null;
  const n = red(fn => fn === 'apartados_lista'
    ? new Promise(r => { soltarLista = r; })
    : fn === 'apartado_serie' ? { ok:true } : undefined);
  const s = abrir({ search:'?apartado=42&accion=asignar', fetch: n.fetch });
  if(!s.err){
    s.el('serie').value = 'SERIE-CARGANDO';
    s.enterSerie();
    await esperar();
    ok('antes de cargar el apartado, Enter no llama a apartado_serie',
       !n.llamadas.some(l => l.fn === 'apartado_serie'));
    ok('ni abre seguro ni crea venta normal',
       !s.seguroAbierto() && s.correr('_pendingVenta') === null && s.cola().length === 0);
    if(soltarLista) soltarLista([]);
    await esperar();
  }
}
{
  // 2b · Si falló la carga del apartado (sin red): Enter no hace nada
  const n = red(() => undefined);
  const s = abrir({ search:'?apartado=42&accion=asignar', fetch: n.fetch });
  if(!s.err){
    await esperar();
    s.el('serie').value = 'SERIE-SIN-CARGAR';
    s.enterSerie();
    await esperar();
    ok('si falló la carga del apartado, Enter no llama a apartado_serie',
       !n.llamadas.some(l => l.fn === 'apartado_serie'));
    ok('ni crea venta normal', !s.seguroAbierto() && s.cola().length === 0 && s.correr('items.length') === 0);
  }
}
{
  // 2c · Ningún camino alterno crea venta normal en modo apartado
  const n = red(fn => fn === 'apartados_lista'
    ? [{ id:42, sku:'100308512', cliente:'Cliente Prueba', color:'Equipo Prueba', serie:'' }]
    : fn === 'venta_guardar' ? { ok:true, id:99 } : undefined);
  const s = abrir({ search:'?apartado=42&accion=asignar', fetch: n.fetch });
  if(!s.err){
    await esperar();
    s.el('serie').value = 'SERIE-CAMINOS';
    s.el('sku').value = '100308512';
    s.el('precio').value = '3499';
    s.el('btnAdd').onclick();
    ok('btnAdd.onclick directo no abre seguro en modo apartado', !s.seguroAbierto() && s.correr('_pendingVenta') === null);
    s.caja.avisoSerieSigue();
    ok('avisoSerieSigue no abre seguro en modo apartado', !s.seguroAbierto() && s.correr('_pendingVenta') === null);
    s.correr(`_pendingVenta = { id:'x', serie:'SERIE-CAMINOS', sku:'100308512', precio:'3499',
      desc:'X', vend:'Prueba Uno', fecha:'26/12/2026', hora:'12:00', exhibicion:false };`);
    s.caja.finalizarVenta(true);
    await esperar();
    ok('finalizarVenta directo no guarda venta normal en modo apartado',
       s.correr('items.length') === 0 && s.cola().length === 0 && !n.llamadas.some(l => l.fn === 'venta_guardar'));
  }
}
{
  // 2d · Modo entregar: Enter llama a apartado_entregar y nunca crea venta normal
  const n = red(fn => fn === 'apartados_lista'
    ? [{ id:42, sku:'100308512', cliente:'Cliente Prueba', color:'Equipo Prueba', serie:'SERIE-ENT-42' }]
    : fn === 'apartado_entregar' ? { ok:true } : undefined);
  const s = abrir({ search:'?apartado=42&accion=entregar', fetch: n.fetch });
  if(!s.err){
    await esperar();
    s.enterSerie();
    await esperar();
    const ent = n.llamadas.filter(l => l.fn === 'apartado_entregar');
    ok('en entregar, Enter llama 1 vez a apartado_entregar', ent.length === 1, 'llamadas: ' + ent.length);
    ok('con serie precargada y p_quien',
       ent.length === 1 && ent[0].cuerpo.p_serie === 'SERIE-ENT-42' && ent[0].cuerpo.p_quien === 'Prueba Uno',
       JSON.stringify(ent[0] && ent[0].cuerpo));
    ok('en entregar, nunca crea venta normal',
       !s.seguroAbierto() && s.correr('items.length') === 0 && s.cola().length === 0);
  }
}

/* ── 3 · Enter repetido mientras guarda en modo apartado ───────────────── */
{
  let resolver = null;
  const n = red(fn => {
    if(fn === 'apartados_lista')
      return [{ id:42, sku:'100308512', cliente:'Cliente Prueba', color:'Equipo Prueba', serie:'' }];
    if(fn === 'apartado_serie')
      return new Promise(r => { resolver = r; });
    return undefined;
  });
  const s = abrir({ search:'?apartado=42&accion=asignar', fetch: n.fetch });
  if(!s.err){
    await esperar();
    s.el('serie').value = 'SERIE-REP-01';
    s.enterSerie();
    s.enterSerie();
    s.enterSerie();
    s.el('apModoBtn').click();
    await esperar();
    ok('repetir Enter mientras guarda envía solo 1 vez',
       n.llamadas.filter(l => l.fn === 'apartado_serie').length === 1,
       'llamadas: ' + n.llamadas.filter(l => l.fn === 'apartado_serie').length);

    // Si falla el servidor, debe dejar reintentar
    resolver({ ok:false, error:'esa serie ya es de Otro Cliente' });
    await esperar();
    ok('si falla, el botón se rehabilita para reintentar', s.el('apModoBtn').disabled === false);
    s.enterSerie();
    await esperar();
    ok('y Enter vuelve a enviar al reintentar',
       n.llamadas.filter(l => l.fn === 'apartado_serie').length === 2,
       'llamadas: ' + n.llamadas.filter(l => l.fn === 'apartado_serie').length);

    // Si tiene éxito, no reenvía aunque vuelvan a dar Enter antes de salir
    resolver({ ok:true });
    await esperar();
    s.enterSerie();
    await esperar();
    ok('tras confirmar con éxito, otro Enter no duplica el envío',
       n.llamadas.filter(l => l.fn === 'apartado_serie').length === 2,
       'llamadas: ' + n.llamadas.filter(l => l.fn === 'apartado_serie').length);
  }
}

/* ── 4 · Captura normal: exige SKU y precio > 0, deja producto nuevo ───── */
{
  const s = abrir();
  ok('captura normal arranca', !s.err, s.err);
  if(!s.err){
    // Sin SKU
    s.limpiarFoco();
    s.el('serie').value = 'SERIE-SIN-SKU';
    s.el('sku').value = '';
    s.el('precio').value = '2999';
    s.el('btnAdd').onclick();
    ok('sin SKU no abre el seguro', !s.seguroAbierto() && s.correr('_pendingVenta') === null);
    ok('sin SKU avisa en ámbar que falta el SKU',
       s.toast().cls.indexOf('warn') >= 0 && /sku/i.test(s.toast().txt), JSON.stringify(s.toast()));
    ok('sin SKU lleva el foco al campo sku', s.foco() === 'sku', s.foco());

    // Sin precio
    s.limpiarFoco();
    s.el('sku').value = '100245689';
    s.el('precio').value = '';
    s.el('btnAdd').onclick();
    ok('sin precio no abre el seguro', !s.seguroAbierto() && s.correr('_pendingVenta') === null);
    ok('sin precio avisa en ámbar que falta el precio',
       s.toast().cls.indexOf('warn') >= 0 && /precio/i.test(s.toast().txt), JSON.stringify(s.toast()));
    ok('sin precio lleva el foco al campo precio', s.foco() === 'precio', s.foco());

    // Precio 0, negativo o texto inválido
    for(const malo of ['0', '0.00', '-500', 'abc']){
      s.limpiarFoco();
      s.el('precio').value = malo;
      s.el('btnAdd').onclick();
      ok('precio «' + malo + '» no abre el seguro', !s.seguroAbierto() && s.correr('_pendingVenta') === null);
      ok('precio «' + malo + '» lleva el foco a precio', s.foco() === 'precio', s.foco());
    }

    // Producto nuevo (fuera de catálogo) con SKU y precio a mano: SÍ se guarda
    s.el('serie').value = 'SERIE-NUEVO-01';
    s.el('sku').value = '100999888';
    s.el('precio').value = '$7,999.50';
    s.el('desc').value = '';
    s.el('btnAdd').onclick();
    ok('producto nuevo con SKU y precio a mano SÍ abre el seguro', s.seguroAbierto());
    s.caja.finalizarVenta(true);
    const c = s.cola();
    ok('y se encola con su SKU y precio',
       c.length === 1 && c[0].p_sku === '100999888' && c[0].p_precio === 7999.5 && c[0].p_seguro === true,
       JSON.stringify(c[0]));
  }
}

/* ── 5 · Foto solo serie: ámbar en captura normal, verde en apartado ───── */
{
  // Captura normal · código de barras solo serie
  const s = abrir({ lector: { leerEtiqueta: async () => ({ upc:'', serie:'S-SOLO-BAR', viaSerie:'barras' }),
                              claseCodigo: () => '' } });
  if(!s.err){
    await s.caja.processImage({});
    ok('foto solo serie en captura normal da aviso ámbar',
       s.toast().cls.indexOf('warn') >= 0, JSON.stringify(s.toast()));
    ok('y dice que falta el producto', /producto/i.test(s.toast().txt), s.toast().txt);
  }
}
{
  // Captura normal · OCR solo serie
  const s = abrir({ lector: { leerEtiqueta: async () => ({ upc:'', serie:'S-SOLO-OCR', viaSerie:'ocr' }),
                              claseCodigo: () => '' } });
  if(!s.err){
    await s.caja.processImage({});
    ok('foto solo serie por OCR en captura normal da aviso ámbar y pide producto',
       s.toast().cls.indexOf('warn') >= 0 && /producto/i.test(s.toast().txt), JSON.stringify(s.toast()));
  }
}
{
  // Contraprueba · captura normal con serie y producto del catálogo → verde
  const s = abrir({ lector: { leerEtiqueta: async () => ({ upc:'6942103138782', serie:'S-COMP-1', viaSerie:'barras' }),
                              claseCodigo: () => '' } });
  if(!s.err){
    await s.caja.processImage({});
    ok('foto con serie y producto en captura normal sigue dando aviso verde',
       s.toast().cls.indexOf('ok') >= 0 && s.toast().cls.indexOf('warn') < 0, JSON.stringify(s.toast()));
  }
}
{
  // Modo apartado · foto solo serie → verde y NO pide producto
  const n = red(fn => fn === 'apartados_lista'
    ? [{ id:42, sku:'100308512', cliente:'Cliente Prueba', color:'Equipo Prueba', serie:'' }]
    : undefined);
  const s = abrir({ search:'?apartado=42&accion=asignar', fetch: n.fetch,
    lector: { leerEtiqueta: async () => ({ upc:'', serie:'S-AP-FOTO', viaSerie:'barras' }),
              claseCodigo: () => '' } });
  if(!s.err){
    await esperar();
    await s.caja.processImage({});
    ok('foto solo serie en modo apartado da aviso verde (no pide producto)',
       s.toast().cls.indexOf('ok') >= 0 && !/falta el producto/i.test(s.toast().txt),
       JSON.stringify(s.toast()));
  }
}

/* ── 6 · Borrador de captura normal aislado del modo apartado ──────────── */
{
  // 6a · Ligar serie del cliente A no guarda borrador; al abrir cliente B o captura normal no aparece A
  const nA = red(fn => fn === 'apartados_lista'
    ? [{ id:42, sku:'100308512', cliente:'Cliente Prueba', color:'Equipo Prueba', serie:'' }]
    : fn === 'apartado_serie' ? { ok:true } : undefined);
  const sA = abrir({ search:'?apartado=42&accion=asignar', fetch: nA.fetch });
  if(!sA.err){
    await esperar();
    sA.el('serie').value = 'SERIE-CLIENTE-A';
    sA.el('serie').dispatch('input', {});
    sA.ocultarPagina();
    sA.enterSerie();
    await esperar();
    ok('en modo apartado, teclear y ocultar la página no escribe BKEY',
       !sA.LS.odemas_captura_borrador, sA.LS.odemas_captura_borrador);

    // Abrir el apartado del cliente B con el mismo localStorage: campo vacío
    const nB = red(fn => fn === 'apartados_lista'
      ? [{ id:43, sku:'100308512', cliente:'Otro Cliente', color:'Equipo Prueba', serie:'' }]
      : undefined);
    const sB = abrir({ search:'?apartado=43&accion=asignar', fetch: nB.fetch, ls: sA.LS });
    if(!sB.err){
      await esperar();
      ok('al abrir el apartado de otro cliente, no aparece la serie del anterior',
         !sB.el('serie').value, sB.el('serie').value);
    }
    // Abrir una captura normal con el mismo localStorage: campo vacío
    const sN = abrir({ ls: sA.LS });
    if(!sN.err){
      ok('al volver a captura normal tras un apartado, no aparece la serie del apartado',
         !sN.el('serie').value, sN.el('serie').value);
    }
  }
}
{
  // 6b · Si ya había borrador de captura normal, el modo apartado ni lo restaura ni lo pisa ni lo borra
  const borradorOriginal = JSON.stringify({
    ts: Date.now(), serie:'SERIE-NORMAL-MEDIAS', sku:'100245689',
    precio:'2999', desc:'Equipo Normal'
  });
  const n = red(fn => fn === 'apartados_lista'
    ? [{ id:42, sku:'100308512', cliente:'Cliente Prueba', color:'Equipo Prueba', serie:'' }]
    : fn === 'apartado_serie' ? { ok:true } : undefined);
  const sAp = abrir({ search:'?apartado=42&accion=asignar', fetch: n.fetch,
    ls: { odemas_captura_borrador: borradorOriginal } });
  if(!sAp.err){
    await esperar();
    ok('en modo apartado NO se restaura el borrador de la captura normal',
       !sAp.el('serie').value && !sAp.el('sku').value && !sAp.el('precio').value && !sAp.el('desc').value,
       JSON.stringify({ s:sAp.el('serie').value, k:sAp.el('sku').value, p:sAp.el('precio').value }));

    // Teclear serie del apartado y ocultar la página no pisa el borrador normal
    sAp.el('serie').value = 'SERIE-AP-TEMP';
    sAp.el('serie').dispatch('input', {});
    sAp.ocultarPagina();
    ok('teclear y ocultar la página en modo apartado no pisa el borrador normal',
       sAp.LS.odemas_captura_borrador === borradorOriginal, sAp.LS.odemas_captura_borrador);

    // Vaciar los campos en modo apartado (y ocultar la página) no borra el borrador normal
    sAp.el('serie').value = '';
    sAp.el('serie').dispatch('input', {});
    sAp.ocultarPagina();
    sAp.correr('tirarBorrador()');
    ok('vaciar campos o tirarBorrador en modo apartado no borra el borrador normal',
       sAp.LS.odemas_captura_borrador === borradorOriginal, sAp.LS.odemas_captura_borrador);

    // Al regresar a captura normal, el borrador original sigue intacto y sí se restaura
    const sNorm = abrir({ ls: { odemas_captura_borrador: sAp.LS.odemas_captura_borrador } });
    if(!sNorm.err){
      ok('al volver a captura normal, su borrador se restaura intacto',
         sNorm.el('serie').value === 'SERIE-NORMAL-MEDIAS' &&
         sNorm.el('sku').value === '100245689' &&
         sNorm.el('precio').value === '2999' &&
         sNorm.el('desc').value === 'Equipo Normal',
         JSON.stringify({ s:sNorm.el('serie').value, k:sNorm.el('sku').value, p:sNorm.el('precio').value }));
    }
  }
}
{
  // 6c · Contraprueba: en captura normal, input y visibilitychange SÍ guardan el borrador
  const s = abrir();
  if(!s.err){
    s.el('serie').value = 'SERIE-GUARDAR-NORM';
    s.ocultarPagina();
    const g = s.LS.odemas_captura_borrador && JSON.parse(s.LS.odemas_captura_borrador);
    ok('en captura normal, ocultar la página sí guarda el borrador',
       !!(g && g.serie === 'SERIE-GUARDAR-NORM'), s.LS.odemas_captura_borrador);
  }
}

if(fallos.length){
  console.log('captura_apartado_y_precio: ' + fallos.length + ' fallo(s)');
  fallos.forEach(f => console.log('  - ' + f));
  process.exit(1);
}
console.log('captura apartado y precio: modo apartado blindado contra ventas normales, Enter ejecuta apartado una sola vez, captura exige SKU y precio, y foto solo serie avisa en ámbar');
})().catch(e => { console.log('captura_apartado_y_precio: reventó · ' + (e && e.stack || e)); process.exit(1); });
