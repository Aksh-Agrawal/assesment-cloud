-- Phase 2-6 runtime access; only the existing server role; no legacy table changes.
BEGIN;

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='assessment_backend' AND NOT rolsuper AND NOT rolbypassrls) THEN RAISE EXCEPTION 'Expected restricted backend role missing or unsafe'; END IF; END $$;

GRANT SELECT, INSERT ON TABLE public.student_accounts TO assessment_backend;

GRANT UPDATE (status, updated_at) ON TABLE public.student_accounts TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.student_accounts FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.student_accounts FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.student_accounts FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT ON TABLE public.student_password_credentials TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.student_password_credentials FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.student_password_credentials FOR INSERT TO assessment_backend WITH CHECK (true);

GRANT SELECT, INSERT, DELETE ON TABLE public.student_sessions TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.student_sessions FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.student_sessions FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_delete ON public.student_sessions FOR DELETE TO assessment_backend USING (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.study_profiles TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.study_profiles FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.study_profiles FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.study_profiles FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.profile_link_sessions TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.profile_link_sessions FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.profile_link_sessions FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.profile_link_sessions FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.profile_device_links TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.profile_device_links FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.profile_device_links FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.profile_device_links FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.student_library_publications TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.student_library_publications FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.student_library_publications FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.student_library_publications FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.library_selections TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.library_selections FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.library_selections FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.library_selections FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.profile_content_deliveries TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.profile_content_deliveries FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.profile_content_deliveries FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.profile_content_deliveries FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.practice_sessions TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.practice_sessions FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.practice_sessions FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.practice_sessions FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT ON TABLE public.institutes TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.institutes FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.institutes FOR INSERT TO assessment_backend WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.institute_staff_memberships TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.institute_staff_memberships FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.institute_staff_memberships FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.institute_staff_memberships FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.institute_memberships TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.institute_memberships FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.institute_memberships FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.institute_memberships FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE ON TABLE public.institute_invitations TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.institute_invitations FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.institute_invitations FOR INSERT TO assessment_backend WITH CHECK (true);

CREATE POLICY assessment_backend_update ON public.institute_invitations FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);

GRANT SELECT, INSERT ON TABLE public.institute_groups TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.institute_groups FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.institute_groups FOR INSERT TO assessment_backend WITH CHECK (true);

GRANT SELECT, INSERT ON TABLE public.institute_group_members TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.institute_group_members FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.institute_group_members FOR INSERT TO assessment_backend WITH CHECK (true);

GRANT SELECT, INSERT ON TABLE public.institute_assignments TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.institute_assignments FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.institute_assignments FOR INSERT TO assessment_backend WITH CHECK (true);

GRANT SELECT, INSERT ON TABLE public.institute_assignment_recipients TO assessment_backend;

CREATE POLICY assessment_backend_select ON public.institute_assignment_recipients FOR SELECT TO assessment_backend USING (true);

CREATE POLICY assessment_backend_insert ON public.institute_assignment_recipients FOR INSERT TO assessment_backend WITH CHECK (true);

COMMIT;
