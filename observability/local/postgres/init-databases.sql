-- Idempotent local database initialization for AtlasIDP and Backstage.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'backstage') THEN
    CREATE ROLE backstage WITH LOGIN PASSWORD 'backstage';
  END IF;
END
$$;

SELECT 'CREATE DATABASE atlasidp'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'atlasidp')\gexec

SELECT 'CREATE DATABASE backstage OWNER backstage'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'backstage')\gexec

GRANT ALL PRIVILEGES ON DATABASE backstage TO backstage;
