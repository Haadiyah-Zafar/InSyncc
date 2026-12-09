import {
  api,
  type Material,
  type Topic,
  type TutoringSession,
} from "../../lib/insync";

// One class's topics, the learner's tutoring sessions (newest first) and its
// ready materials, loaded from the live API (#23, #27, #30).
export type ClassData = {
  topics: Topic[];
  sessions: (TutoringSession & { topic: Topic })[];
  materials: (Material & { topic: Topic })[];
};

export async function loadClass(classId: string): Promise<ClassData> {
  const topics = await api.topics(classId);
  const perTopic = await Promise.all(
    topics.map(async (topic) => {
      const [sessions, materials] = await Promise.all([
        api.tutoringSessions(topic.topic_id),
        api.materials(topic.topic_id),
      ]);
      return {
        sessions: sessions.map((s) => ({ ...s, topic })),
        materials: materials.map((m) => ({ ...m, topic })),
      };
    }),
  );
  return {
    topics,
    sessions: perTopic
      .flatMap((t) => t.sessions)
      .sort((a, b) => b.started_at.localeCompare(a.started_at)),
    materials: perTopic
      .flatMap((t) => t.materials)
      .filter((m) => m.status === "ready")
      .sort((a, b) => b.uploaded_at.localeCompare(a.uploaded_at)),
  };
}
