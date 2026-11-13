-- Consumo de modelos fuera de una corrida (panel, pruebas a mano): se anota con run_id null.
alter table fabrica.consumo_llm alter column run_id drop not null;
