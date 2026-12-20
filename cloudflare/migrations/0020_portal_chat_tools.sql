-- Chat: replies, change requests on delivered photos, edits and deletes (portal 0007_chat_replies_changes).
ALTER TABLE "portal_message" ADD COLUMN "about_file_id" bigint NULL REFERENCES "portal_attachment" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "portal_message" ADD COLUMN "changed_at" datetime NULL;
ALTER TABLE "portal_message" ADD COLUMN "deleted_at" datetime NULL;
ALTER TABLE "portal_message" ADD COLUMN "edited_at" datetime NULL;
ALTER TABLE "portal_message" ADD COLUMN "reply_to_id" bigint NULL REFERENCES "portal_message" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "portal_message" ADD COLUMN "resolved_at" datetime NULL;
ALTER TABLE "portal_message" ADD COLUMN "resolved_by_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "portal_project" ADD COLUMN "chat_changed_at" datetime NULL;
CREATE INDEX "portal_message_about_file_id_cf68fa65" ON "portal_message" ("about_file_id");
CREATE INDEX "portal_message_changed_at_a68317e8" ON "portal_message" ("changed_at");
CREATE INDEX "portal_message_reply_to_id_aa233ca4" ON "portal_message" ("reply_to_id");
CREATE INDEX "portal_message_resolved_by_id_d04db70b" ON "portal_message" ("resolved_by_id");
