-- Run ONCE on a NEW candidate as DB bootstrap administrator; no passwords in this file.
-- psql -v ON_ERROR_STOP=on -v migration_role=genesis_migrator -v runtime_role=genesis_runtime
CREATE ROLE :"migration_role" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE :"runtime_role" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE :"DBNAME" TO :"migration_role", :"runtime_role";
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO :"migration_role";
-- Set both passwords privately via interactive psql \password, never CLI -v values.
