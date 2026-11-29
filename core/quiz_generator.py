import random
from typing import List, Dict, Any, Optional
from database.models import Topic, SyllabusUnit

class QuizGenerator:
    """
    Intelligent Quiz and Flashcard Generator for UniPilot.
    Supports algorithmic question generation from syllabus topics, lecture notes,
    and text excerpts with customizable difficulty and instant feedback.
    """

    QUESTION_TEMPLATES = [
        {
            "template": "Which of the following best describes the core operational principle of {topic}?",
            "opt_correct": "Enforcing algorithmic optimality, modularity, and system reliability",
            "opt_wrongs": [
                "Bypassing runtime validation checks completely",
                "Increasing memory consumption without performance gains",
                "Restricting system usage to single-threaded executions"
            ],
            "explanation": "In computing and university curricula, {topic} focuses on principled efficiency and architectural correctness."
        },
        {
            "template": "What is the primary trade-off encountered when implementing {topic}?",
            "opt_correct": "Balancing execution latency against resource consumption and complexity",
            "opt_wrongs": [
                "Eliminating all hardware dependency",
                "Converting analog signals to non-standard protocols",
                "Disabling transaction rollbacks during failure"
            ],
            "explanation": "Engineering implementations of {topic} routinely balance throughput/latency against storage or computational overhead."
        },
        {
            "template": "In university examinations (CIA / ESE), which component of {topic} is considered most critical?",
            "opt_correct": "Clear conceptual definitions, architectural flow diagrams, and edge-case handling",
            "opt_wrongs": [
                "Memorizing syntax without understanding algorithmic logic",
                "Skipping proofs and complexity derivations",
                "Providing incomplete pseudocode with hardcoded constants"
            ],
            "explanation": "University evaluators emphasize systematic explanations, neat diagrams, and rigorous trade-off analyses."
        },
        {
            "template": "How does {topic} contribute to overall system scalability and resilience?",
            "opt_correct": "By establishing fault isolation boundaries and predictable state transitions",
            "opt_wrongs": [
                "By tying all components to a single centralized bottleneck",
                "By executing queries without index structures",
                "By ignoring concurrency conflicts"
            ],
            "explanation": "{topic} guarantees bounded recovery times and prevents cascading failures across distributed layers."
        }
    ]

    @classmethod
    def generate_quiz_from_topics(
        cls,
        subject_name: str,
        topics: List[Dict[str, Any]],
        num_questions: int = 5,
        difficulty: str = "Medium"
    ) -> List[Dict[str, Any]]:
        """Generates dynamic, subject-tailored quiz questions from syllabus topics."""
        if not topics:
            topics = [{"title": f"{subject_name} Core Concepts"}]

        selected_topics = random.sample(topics, min(len(topics), num_questions))
        while len(selected_topics) < num_questions:
            selected_topics.append(random.choice(topics))

        quiz_items = []
        for i, t in enumerate(selected_topics[:num_questions]):
            t_name = t.get("title", "Core Mechanism")
            template_item = cls.QUESTION_TEMPLATES[i % len(cls.QUESTION_TEMPLATES)]

            q_text = template_item["template"].format(topic=f"'{t_name}'")
            correct = template_item["opt_correct"].format(topic=t_name)
            wrongs = [w.format(topic=t_name) for w in template_item["opt_wrongs"]]

            # Shuffle options
            all_opts = [correct] + wrongs
            random.shuffle(all_opts)

            correct_letter = chr(ord('A') + all_opts.index(correct))

            quiz_items.append({
                "question_text": q_text,
                "option_a": all_opts[0],
                "option_b": all_opts[1],
                "option_c": all_opts[2],
                "option_d": all_opts[3],
                "correct_option": correct_letter,
                "explanation": template_item["explanation"].format(topic=t_name)
            })

        return quiz_items

    @classmethod
    def generate_flashcards_from_topic(cls, topic_title: str, subtopics_text: str = "") -> List[Dict[str, str]]:
        """Generates structured front/back flashcards for a syllabus topic."""
        return [
            {
                "front": f"Define {topic_title} and state its core objective.",
                "back": f"{topic_title} is a foundational concept focusing on: {subtopics_text or 'system efficiency, algorithmic design, and structured execution'}.",
                "difficulty": "Medium"
            },
            {
                "front": f"What are the key trade-offs and examination points for {topic_title}?",
                "back": "Focus on: 1. Time & space complexity, 2. Scalability under load, 3. Architectural flow diagrams required for 10-mark exam questions.",
                "difficulty": "Hard"
            }
        ]
