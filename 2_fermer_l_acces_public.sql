-- À lancer dans Supabase une fois la nouvelle application en service et l'ancienne arrêtée.
--
-- Active la sécurité par ligne (RLS) sur toutes les tables et retire les droits des clés publiques. La nouvelle
-- application n'est pas concernée : elle se connecte directement à la base. L'ancienne cessera de fonctionner.
-- Aucune donnée n'est modifiée.

BEGIN;

DO $$
DECLARE t record;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.tablename);
    EXECUTE format('REVOKE ALL ON public.%I FROM anon, authenticated', t.tablename);
  END LOOP;
END $$;

COMMIT;
