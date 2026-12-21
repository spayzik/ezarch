#!/usr/bin/env bash
# Run only with synthetic data. Target databases must not exist yet.
set -euo pipefail
umask 077
export DB_HOST=127.0.0.1 DB_PORT="${EZ_PG_PORT:-55432}"
backup=${1:?Provide a custom pg_dump of the synthetic R10 (025) database}
db=ezarch_readiness_upgrade_test
restored=ezarch_readiness_restore_test
out=$(mktemp -d)
echo "Results $out"
run_db() { docker compose exec -T db "$@"; }
sql() { run_db psql -U postgres "$1" -At -v ON_ERROR_STOP=1 -c "$2"; }
snapshot() {
 for table in systems flows fields mapping changes contract_versions import_evidence costs licenses allocations saving_proofs sources proposals aliases peer_reviews route_links incident operational_links incident_effects assignments signatures;do
   sql "$1" "select '$table',count(*),coalesce(md5(string_agg(to_jsonb(t)::text,chr(10) order by to_jsonb(t)::text)), '-') from $table t"
 done
 sql "$1" "select 'expenses',count(*),md5(string_agg((to_jsonb(e)-'included'-'contract'-'rate_source')::text,chr(10) order by reference,kind,period)) from expenses e"
}
run_db createdb -U postgres "$db"
run_db pg_restore -U postgres --exit-on-error -d "$db" < "$backup"
test "$(sql "$db" 'select version_num from alembic_version')" = 025
test "$(sql "$db" 'select count(*) from systems')" -gt 0
sql "$db" "insert into expenses values (2026,'actual','SYN-025',25.01,'RUB',1,null,'service','demo','OPEX',0,25.01)"
# Synthetic legacy invoice, confirmation and identity to verify cross-table FKs.
sql "$db" "insert into expenses values (2026,'actual','SYN-LIC-025',6400000,'RUB',1,null,'license','demo','OPEX',0,6400000);
insert into allocations values(2026,'actual','SYN-LIC-025','CRM',100,6400000);
insert into saving_proofs(contract,period,reference,system,document,baseline,paid,transition,actor)
 values('CRM-24',2026,'SYN-LIC-025','CRM','SYN-NOTICE-025',8000000,6400000,100000,'finance');
insert into aliases(id,data) values('historical-025',jsonb_build_object('external_id','historical-025','system_id','ERP','alias','Legacy-ERP','environment','PROD','source','routes/check'))"
snapshot "$db" > "$out/025"
export DB_NAME=$db
alembic upgrade head
test "$(sql "$db" 'select version_num from alembic_version')" = 033
test "$(sql "$db" "select count(*) from expenses where included or contract is not null or rate_source is not null")" = 0
test "$(sql "$db" "select count(*) from alias_decisions where alias='Legacy-ERP' and operation='bind'")" = 1
snapshot "$db" > "$out/033"
diff -u "$out/025" "$out/033"
alembic downgrade 025
snapshot "$db" > "$out/rollback"
diff -u "$out/025" "$out/rollback"
alembic upgrade head
run_db pg_dump -U postgres -Fc "$db" >"$out/033.dump"
run_db createdb -U postgres "$restored"
run_db pg_restore -U postgres --exit-on-error -d "$restored" < "$out/033.dump"
snapshot "$restored" > "$out/restored"
diff -u "$out/033" "$out/restored"
cut -d'|' -f1,2 "$out/restored"
echo "PASS 025 -> 033 -> 025 -> 033 -> restore"
