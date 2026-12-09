// Typed calls to the live InSync backend (#21, #23, #27, #30). Field names follow
// the FastAPI response models; see backend/README.md for each endpoint.
import { apiRequest } from "./api";

export type Me = {
  user_id: string;
  role: "student" | "teacher";
  full_name: string;
  email: string;
};
export type ClassSummary = {
  class_id: string;
  name: string;
  status: "active" | "archived";
  teacher_name: string;
  relation: "teacher" | "enrolled" | "invited";
  created_at: string;
};
export type Invitation = {
  class_id: string;
  class_name: string;
  teacher_name: string;
};
export type Topic = {
  topic_id: string;
  class_id: string;
  name: string;
  description: string | null;
};
export type Concept = { concept_id: string; topic_id: string; name: string };
export type Material = {
  material_id: string;
  topic_id: string;
  title: string;
  status: "processing" | "ready" | "failed";
  file_name: string;
  file_type: "pdf" | "docx" | "markdown" | "text";
  uploaded_at: string;
  job_id: string | null;
  processing_error: string | null;
};
export type TutoringSession = {
  tutoring_session_id: string;
  topic_id: string;
  level: number;
  started_at: string;
  ended_at: string | null;
};
export type ReplyKind =
  | "answer"
  | "not_covered"
  | "off_topic"
  | "unclear"
  | "not_ready"
  | "unavailable"
  | "quiz_protected";
export type TutorReply = {
  kind: ReplyKind;
  level: number;
  repeated_question: boolean;
  message: string | null;
  explanation: string | null;
  worked_example: string | null;
  check_question: { question: string; options: string[] } | null;
  interaction_id: string | null;
  sources: {
    material_id: string;
    material_title: string;
    chunk_index: number;
  }[];
  ai_generated: boolean;
};
export type SessionMessage = {
  role: "student" | "tutor";
  content: { text?: string } & Partial<TutorReply>;
  created_at: string;
  check_selected: number | null;
  check_correct: boolean | null;
  correct_option: number | null;
};
export type SessionDetail = TutoringSession & { messages: SessionMessage[] };
export type CheckResult = {
  correct: boolean | null;
  selected_option: number | null;
  correct_option: number;
  level: number;
  correct_streak: number;
};

// The tutor may take up to the 45 s interactive deadline (P0-07 S8a).
const TUTOR_TIMEOUT_MS = 60_000;

export const api = {
  me: () => apiRequest<Me>("GET", "/me"),
  classes: () => apiRequest<ClassSummary[]>("GET", "/classes"),
  invitations: () => apiRequest<Invitation[]>("GET", "/invitations"),
  acceptInvitation: (classId: string) =>
    apiRequest<ClassSummary>("POST", `/classes/${classId}/invitation/accept`),
  declineInvitation: (classId: string) =>
    apiRequest<void>("POST", `/classes/${classId}/invitation/decline`),
  topics: (classId: string) =>
    apiRequest<Topic[]>("GET", `/classes/${classId}/topics`),
  topic: (topicId: string) => apiRequest<Topic>("GET", `/topics/${topicId}`),
  concepts: (topicId: string) =>
    apiRequest<Concept[]>("GET", `/topics/${topicId}/concepts`),
  materials: (topicId: string) =>
    apiRequest<Material[]>("GET", `/topics/${topicId}/materials`),
  downloadLink: (materialId: string) =>
    apiRequest<{ url: string; expires_in: number }>(
      "GET",
      `/materials/${materialId}/download`,
    ),
  tutoringSessions: (topicId: string) =>
    apiRequest<TutoringSession[]>(
      "GET",
      `/topics/${topicId}/tutoring-sessions`,
    ),
  startTutoring: (topicId: string) =>
    apiRequest<TutoringSession>(
      "POST",
      `/topics/${topicId}/tutoring-sessions`,
      {
        json: {},
      },
    ),
  tutoringSession: (sessionId: string) =>
    apiRequest<SessionDetail>("GET", `/tutoring-sessions/${sessionId}`),
  ask: (sessionId: string, question: string, key?: string) =>
    apiRequest<TutorReply>(
      "POST",
      `/tutoring-sessions/${sessionId}/questions`,
      { json: { question }, timeoutMs: TUTOR_TIMEOUT_MS },
      key,
    ),
  answerCheck: (interactionId: string, selected: number | null) =>
    apiRequest<CheckResult>(
      "POST",
      `/tutoring-interactions/${interactionId}/answer`,
      { json: { selected_option: selected } },
    ),
  endTutoring: (sessionId: string) =>
    apiRequest<TutoringSession>("POST", `/tutoring-sessions/${sessionId}/end`),
};
