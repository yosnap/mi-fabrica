-- Consumo de modelos de lenguaje: una fila por llamada, atribuida a corrida y estación.
-- tokens y coste son null cuando el proveedor no informa del uso o el modelo no tiene precio.
create table fabrica.consumo_llm (
  id bigint generated always as identity primary key,
  run_id text not null references fabrica.runs(run_id) on delete cascade,
  estacion text not null,
  modelo text not null,
  tokens_entrada bigint,
  tokens_salida bigint,
  coste_usd numeric(12,6),
  creado timestamptz not null default now()
);
create index consumo_llm_run_idx on fabrica.consumo_llm (run_id);
create index consumo_llm_creado_idx on fabrica.consumo_llm (creado);

alter table fabrica.consumo_llm enable row level security;
revoke all on fabrica.consumo_llm from public, anon, authenticated;
