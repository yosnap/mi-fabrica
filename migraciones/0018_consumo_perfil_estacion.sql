-- El radar suma el consumo de su estación por perfil tras cada llamada: este índice evita recorrer todo el historial.
create index if not exists consumo_llm_perfil_estacion_idx on fabrica.consumo_llm (perfil, estacion, creado);
