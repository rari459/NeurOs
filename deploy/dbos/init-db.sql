-- Create the DBOS/NeurOs workflow-state database.
-- This script runs once on first Postgres volume initialization via
-- /docker-entrypoint-initdb.d/. Paperclip uses the 'paperclip' database
-- (created automatically by POSTGRES_DB); DBOS uses 'neuros'.
-- Both databases share the same 'paperclip' role and the same named volume.

CREATE DATABASE neuros
  OWNER paperclip
  ENCODING 'UTF8'
  TEMPLATE template0;

\connect neuros

-- Grant the application user full rights on the DBOS schema once DBOS
-- initialises it. This is a no-op until DBOS creates the schema.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO paperclip;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO paperclip;
