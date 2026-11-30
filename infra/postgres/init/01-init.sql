-- Runs once, on first initialisation of the database volume.
CREATE EXTENSION IF NOT EXISTS vector;

-- Isolated database for the automated test-suite.
CREATE DATABASE legal_ai_test;
\connect legal_ai_test
CREATE EXTENSION IF NOT EXISTS vector;
