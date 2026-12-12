-- ============================================================
-- REVERSA de supabase_promos_historial.sql (fuera de armar_sql.py a propósito) · TABLERO ODEMÁS (11-dic-2026)
-- ============================================================
-- ⚠️ BORRA HISTORIAL: de cada SKU se queda UNA promo (la vigente hoy; si no
-- rige ninguna, la de fin más lejano). Solo si el cambio dio problemas.
-- Las funciones que devuelve son las del diagnóstico de odemás (iguales a las
-- de la 1217). Va en UN solo DO: si algo falla, no cambia nada.
-- ============================================================
DO $do$
DECLARE k int; v int; d int;
BEGIN
  SELECT count(*) - count(DISTINCT (store_id, sku)) INTO k FROM public.promos;
  RAISE NOTICE 'Se van a borrar % promos del historial (de cada SKU se queda una).', k;

  -- La que se queda por SKU: la vigente hoy con la misma regla que la app;
  -- si no rige ninguna, la de fin más lejano.
  DELETE FROM public.promos p
   WHERE p.id NOT IN (
     SELECT DISTINCT ON (store_id, sku) id
       FROM public.promos
      ORDER BY store_id, sku,
               ((vigente_desde IS NULL OR vigente_desde <= (now() AT TIME ZONE 'America/Mexico_City')::date)
                AND vigente_hasta >= (now() AT TIME ZONE 'America/Mexico_City')::date) DESC,
               cea_fecha DESC NULLS LAST, cea_num DESC NULLS LAST,
               vigente_hasta DESC, updated_at DESC, id DESC);

  DROP FUNCTION IF EXISTS public.promos_cargadas(text, text);
  
  ALTER TABLE public.promos DROP CONSTRAINT promos_pkey;
  ALTER TABLE public.promos ADD CONSTRAINT promos_pkey PRIMARY KEY (store_id, sku);
  DROP INDEX IF EXISTS public.promos_sku_vigencia;
  DROP INDEX IF EXISTS public.promos_por_cea;
  ALTER TABLE public.promos DROP COLUMN IF EXISTS cea_fecha;
  ALTER TABLE public.promos DROP COLUMN IF EXISTS cea_num;
  ALTER TABLE public.promos DROP COLUMN IF EXISTS cea;
  ALTER TABLE public.promos DROP COLUMN IF EXISTS id;

  EXECUTE $f1$
CREATE OR REPLACE FUNCTION public.promos_vigentes_filas_(p_store text)
 RETURNS TABLE(sku text, producto text, precio_reg numeric, precio_pro numeric, estatus text, msi text, vigente_desde date, vigente_hasta date)
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
  SELECT p.sku, p.producto, p.precio_reg, p.precio_pro, p.estatus, p.msi, p.vigente_desde, p.vigente_hasta
  FROM public.promos p
  WHERE p.store_id = p_store
    AND (p.vigente_desde IS NULL OR p.vigente_desde <= (now() AT TIME ZONE 'America/Mexico_City')::date)
    AND p.vigente_hasta >= (now() AT TIME ZONE 'America/Mexico_City')::date;
$function$
  $f1$;

  EXECUTE $f2$
CREATE OR REPLACE FUNCTION public.carga_promos(p_store text, p_token text, p_filas jsonb, p_by text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
DECLARE n int; sin_fecha int; precio_malo int;
BEGIN
  IF NOT public.escritura_ok_(p_store, p_token) THEN
    RETURN jsonb_build_object('ok', false, 'error', 'no_autorizado');
  END IF;
  IF p_filas IS NULL OR jsonb_typeof(p_filas) <> 'array' THEN
    RETURN jsonb_build_object('ok', false, 'error', 'sin filas');
  END IF;

  CREATE TEMP TABLE _pro ON COMMIT DROP AS
  SELECT DISTINCT ON (sku) * FROM (
    SELECT trim(x->>'sku') AS sku,
           coalesce(x->>'desc','') AS producto,
           nullif(regexp_replace(coalesce(x->>'pr',''),'[^0-9.]','','g'),'')::numeric AS precio_reg,
           nullif(regexp_replace(coalesce(x->>'pp',''),'[^0-9.]','','g'),'')::numeric AS precio_pro,
           nullif(trim(coalesce(x->>'est','')),'') AS estatus,
           nullif(trim(coalesce(x->>'msi','')),'') AS msi,
           nullif(trim(coalesce(x->>'d1','')),'')::date AS vigente_desde,
           nullif(trim(coalesce(x->>'d2','')),'')::date AS vigente_hasta
    FROM jsonb_array_elements(p_filas) x
    WHERE trim(coalesce(x->>'sku','')) <> ''
  ) p ORDER BY sku, vigente_hasta DESC NULLS LAST;

  SELECT count(*) INTO sin_fecha   FROM _pro WHERE vigente_hasta IS NULL;
  SELECT count(*) INTO precio_malo FROM _pro
   WHERE vigente_hasta IS NOT NULL
     AND precio_pro IS NOT NULL AND precio_reg IS NOT NULL
     AND precio_pro >= precio_reg;

  INSERT INTO public.promos (store_id, sku, producto, precio_reg, precio_pro,
                             estatus, msi, vigente_desde, vigente_hasta, subido_por)
  SELECT p_store, sku, producto, precio_reg, precio_pro,
         estatus, msi, vigente_desde, vigente_hasta,
         nullif(trim(coalesce(p_by,'')),'')
  FROM _pro
  WHERE vigente_hasta IS NOT NULL
    AND (precio_pro IS NULL OR precio_reg IS NULL OR precio_pro < precio_reg)
    -- la vigencia al revés también tiene CHECK
    AND (vigente_desde IS NULL OR vigente_desde <= vigente_hasta)
  ON CONFLICT (store_id, sku) DO UPDATE
    SET producto      = excluded.producto,
        precio_reg    = excluded.precio_reg,
        precio_pro    = excluded.precio_pro,
        estatus       = excluded.estatus,
        msi           = excluded.msi,
        vigente_desde = excluded.vigente_desde,
        vigente_hasta = excluded.vigente_hasta,
        subido_por    = coalesce(excluded.subido_por, public.promos.subido_por),
        updated_at    = now();
  GET DIAGNOSTICS n = ROW_COUNT;

  RETURN jsonb_build_object('ok', true, 'promos', n,
                            'sin_fecha', sin_fecha, 'precio_invalido', precio_malo);
EXCEPTION
  WHEN OTHERS THEN
    RETURN jsonb_build_object('ok', false, 'error', SQLSTATE || ': ' || left(SQLERRM, 140));
END $function$
  $f2$;
  -- (La versión vieja de 3 argumentos no se recrea: nadie la llamaba.)

  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                  WHERE conrelid = 'public.promos'::regclass AND contype = 'p'
                    AND pg_get_constraintdef(oid) = 'PRIMARY KEY (store_id, sku)') THEN
    RAISE EXCEPTION 'La llave no volvió a (store_id, sku). Se deshizo todo.';
  END IF;
  SELECT count(*), count(DISTINCT sku) INTO v, d FROM public.promos_vigentes_filas_('1610');
  RAISE NOTICE 'Reversa hecha: % vigentes hoy en la 1610.', v;
END $do$;

NOTIFY pgrst, 'reload schema';
