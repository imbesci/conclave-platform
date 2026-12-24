# Runs inside the cluster (bootstrap-rds-secrets.sh sends it to a short-lived pod). Safe to repeat.
# Needs APP_URL and TEMPORAL_URL (master logins, no database) and TEMPORAL_PASSWORD.
set -eu
export PGOPTIONS="-c client_min_messages=warning"
sql() { psql "$1" -X -q -v ON_ERROR_STOP=1; }

# The agents' own database. Its user signs in with IAM.
sql "$APP_URL/postgres" <<'SQL'
select 'create database conclave_agents'
where not exists (select from pg_database where datname = 'conclave_agents') \gexec
SQL
sql "$APP_URL/conclave_agents" <<'SQL'
select 'create role conclave_agents login nobypassrls'
where not exists (select from pg_roles where rolname = 'conclave_agents') \gexec
select 'grant rds_iam to conclave_agents'
where exists (select from pg_roles where rolname = 'rds_iam') \gexec
grant create, usage on schema public to conclave_agents;
grant all privileges on database conclave_agents to conclave_agents;
SQL

# Temporal signs in as its own role: the master password changes every 7 days, and Temporal reads a password only
# when it starts.
sql "$TEMPORAL_URL/postgres" <<'SQL'
\getenv password TEMPORAL_PASSWORD
select 'create role temporal' where not exists (select from pg_roles where rolname = 'temporal') \gexec
alter role temporal login password :'password';
grant temporal to current_user;
select format('create database %I owner temporal', name)
from unnest(array['temporal', 'temporal_visibility']) name
where not exists (select from pg_database where datname = name) \gexec
select format('alter database %I owner to temporal', datname)
from pg_database
where datname in ('temporal', 'temporal_visibility') and pg_get_userbyid(datdba) <> 'temporal' \gexec
SQL
# Older installs made Temporal's tables as the master user; hand them over so schema updates keep working.
for db in temporal temporal_visibility; do
  sql "$TEMPORAL_URL/$db" <<'SQL'
select format('alter table public.%I owner to temporal', relname)
from pg_class
where relnamespace = 'public'::regnamespace and relkind in ('r', 'p', 'v', 'm') and pg_get_userbyid(relowner) <> 'temporal'
  and not exists (select from pg_depend where objid = pg_class.oid and deptype = 'e') \gexec
select format('alter routine %s owner to temporal', p.oid::regprocedure)
from pg_proc p
where pronamespace = 'public'::regnamespace and pg_get_userbyid(proowner) <> 'temporal'
  and not exists (select from pg_depend where objid = p.oid and deptype = 'e') \gexec
SQL
done
echo "databases and roles are ready"
