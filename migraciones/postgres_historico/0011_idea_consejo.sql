-- El consejo concreto de cada idea: el truco, el dato que sorprende y por qué la mayoría no lo hace.
-- Nullable: las ideas anteriores no lo tienen y siguen sirviendo.
alter table fabrica.ideas add column if not exists consejo text;
