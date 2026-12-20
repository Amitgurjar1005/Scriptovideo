"""
templates - ready-made starting scripts (offline, free). Pick one in the app, type a topic, then edit.
Each template is written so the app picks the right characters, places, feelings, actions and teaching pictures.
"""

TEMPLATES = {
    "story": ("Story with a lesson", """{Title}

One sunny morning, Ravi and his little daughter Minu went to the park.
"Papa, what is {topic}?" asked Minu.
Ravi smiled. "Good question! Let me tell you," he said.
"Hmm, I never knew that!" said Minu.
Ravi pointed ahead. "Look over there. That is why {topic} matters."
"Wow! Thank you, Papa!" Minu said happily.

That evening they reached home. Grandma was waiting.
"Grandma, today I learned about {topic}!" shouted Minu.
Grandma laughed. "Haha, well done, my dear!"

Moral: Always be curious and keep learning.
"""),
    "dialogue": ("Dialogue (Name: line)", """{Title}

Scene 1: At the parking lot
Narrator: Rahul is in a hurry today.
Officer: Good morning, sir. Do you know about {topic}?
Rahul: Hmm, not really. Is it important?
Officer: Yes! Look at this sign. It explains {topic}.
Rahul: Oh no, I am sorry. I did not know.
Officer: No problem. Now you know. Have a nice day!
Rahul: Thank you, officer! Bye!
Narrator: Remember: {topic} keeps everyone safe.
"""),
    "poem": ("Children's poem / rhyme", """{Title}

Come and sing, come and play,
Learn about {topic} today,
Clap your hands and stamp your feet,
Learning makes the day so sweet.

Birds are singing in the sky,
Butterflies go flying by,
Flowers bloom and children smile,
Let us learn and laugh a while.
"""),
    "counting": ("Counting lesson (1, 2, 3...)", """{Title}

Teacher: Good morning, children! Today we will learn {topic}.
Minu: Yay! I love learning!
Teacher: Let us count the apples. One, two, three, four, five!
Ravi: Wow! Five apples!
Teacher: Now count the stars. One, two, three!
Minu: Three stars! (claps)
Teacher: Well done, children! Count with me every day.
"""),
    "alphabet": ("Alphabet lesson (A for Apple)", """{Title}

Teacher: Hello, children! Let us learn the alphabet.
Teacher: A for Apple.
Teacher: B for Ball.
Teacher: C for Cat. The cat says meow!
Teacher: D for Dog. The dog says woof!
Minu: E for Egg!
Teacher: Wonderful! (claps) Now say it with me: A, B, C, D, E!
Ravi: Yay! We learned the alphabet! (dances)
"""),
    "animals": ("Animal sounds", """{Title}

Narrator: Let us visit the farm and meet the animals!
Narrator: Look, this is a cow. The cow says moo!
Narrator: Here is a duck. The duck says quack!
Narrator: See the sheep? The sheep says baa!
Narrator: And this is a dog. The dog says woof!
Minu: Haha! I love the animals!
"""),
}


def fill(key, topic=""):
    """The template text with the topic filled in."""
    title, body = TEMPLATES.get(key, TEMPLATES["story"])
    topic = (topic or "").strip() or {"counting": "counting", "alphabet": "the alphabet", "animals": "animals",
                                      "poem": "the world around us"}.get(key, "parking rules")
    Title = topic[:1].upper() + topic[1:]
    return body.format(topic=topic, Title=Title if key not in ("alphabet", "animals") else
                       {"alphabet": "A for Apple", "animals": "Animal Sounds"}[key])


def listing():
    return [{"key": k, "name": v[0]} for k, v in TEMPLATES.items()]
