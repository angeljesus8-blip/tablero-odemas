-- ============================================================
-- Varias promos por SKU · PASO 0 · DIAGNÓSTICO (solo lectura)
-- ============================================================
-- 11-dic-2026 · TABLERO ODEMÁS (base ecuqtqxmdehzbbsmlxrh, cuenta +odemas).
-- No cambia nada: solo mira. Se copia el resultado completo.
-- Port de la 1217: allá se hizo lo mismo antes de pegar el cambio.
--
-- Por qué antes de escribir el SQL del cambio: el repo trae DOS versiones de
-- la lectura de promos —`promos_vigentes` (supabase_funciones_lectura.sql) y la
-- renombrada `promos_vigentes_filas_` (supabase_candado_lecturas.sql)—, y el
-- cambio tiene que tocar la que está viva y a TODAS las que la llaman por
-- dentro. Ver feedback «Llamadores internos» (tablero_todo → ventas_hoy borró
-- el attach el 30-nov-2026).
-- ============================================================
WITH hoy AS (SELECT (now() AT TIME ZONE 'America/Mexico_City')::date AS d)
SELECT '1 funcion' AS que,
       p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')' AS detalle
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
 WHERE n.nspname = 'public'
   AND p.proname IN ('promos_vigentes', 'promos_vigentes_filas_', 'carga_promos',
                     'estado_datos', 'tablero_todo', 'carga_precio_lista',
                     'escritura_ok_', 'candado_ok_', 'promos_cargadas')
UNION ALL
SELECT '2 la llaman o tocan la tabla', p.proname
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
 WHERE n.nspname = 'public'
   AND p.prosrc ~ '(public\.promos\M|\mpromos_vigentes)'
UNION ALL
SELECT '3 columna', column_name || ' ' || data_type
       || CASE WHEN is_nullable = 'NO' THEN ' not null' ELSE '' END
  FROM information_schema.columns
 WHERE table_schema = 'public' AND table_name = 'promos'
UNION ALL
SELECT '4 restriccion', conname || ': ' || pg_get_constraintdef(oid)
  FROM pg_constraint WHERE conrelid = 'public.promos'::regclass
UNION ALL
SELECT '5 indice', indexdef
  FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'promos'
UNION ALL
SELECT '6 trigger', tgname
  FROM pg_trigger WHERE tgrelid = 'public.promos'::regclass AND NOT tgisinternal
UNION ALL
SELECT '7 rls activo', relrowsecurity::text
  FROM pg_class WHERE oid = 'public.promos'::regclass
UNION ALL
SELECT '7 rls politica', polname FROM pg_policy WHERE polrelid = 'public.promos'::regclass
UNION ALL
SELECT '8 permiso', grantee || ' ' || privilege_type
  FROM information_schema.role_table_grants
 WHERE table_schema = 'public' AND table_name = 'promos'
UNION ALL
SELECT '9 filas', p.store_id
       || ': total ' || count(*)
       || ' · vigentes hoy ' || count(*) FILTER (WHERE (p.vigente_desde IS NULL OR p.vigente_desde <= h.d) AND p.vigente_hasta >= h.d)
       || ' · futuras ' || count(*) FILTER (WHERE p.vigente_desde > h.d)
       || ' · vencidas ' || count(*) FILTER (WHERE p.vigente_hasta < h.d)
  FROM public.promos p CROSS JOIN hoy h
 GROUP BY p.store_id
UNION ALL
SELECT '99 definicion ' || p.proname, pg_get_functiondef(p.oid)
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
 WHERE n.nspname = 'public'
   AND p.proname IN ('promos_vigentes', 'promos_vigentes_filas_', 'carga_promos', 'escritura_ok_')
ORDER BY 1, 2;
