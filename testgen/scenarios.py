"""Test scenarios. Each beat: say (text, mistakes included on purpose), pause after (s), do: screen actions relative to the
beat start ("at" seconds, negative = from the beat end; "d": "beat" = until the beat ends).

Coordinates are for the 1920x1080 fake desktop: code line n sits at y = 89 + (n - 1) * 26.35, text starts at x = 336.
"""


def ly(n: int) -> int:
    return int(89 + (n - 1) * 26.35)


REACT_CODE = """import { useState } from "react";

export default function Counter() {

}
"""

PY_BUG = """def load_scores(path):
    scores = {}
    with open(path) as f:
        for line in f:
            name, score = line.split(",")
            scores[name] = int(score)
    return scores


def average(scores):
    total = sum(scores.values())
    return total / len(scores)


print(average(load_scores("scores.csv")))
"""

DOCS = """
<h1>List comprehensions</h1>
<p>List comprehensions provide a concise way to create lists. Common applications are to make new lists where each element is the result of some operation applied to each member of another sequence.</p>
<h2>The long way</h2>
<pre id="loop">squares = []
for x in range(10):
    squares.append(x ** 2)</pre>
<p>Note that this creates (or overwrites) a variable named <code>x</code> that still exists after the loop completes.</p>
<h2>The comprehension</h2>
<pre id="comp">squares = [x ** 2 for x in range(10)]</pre>
<p>A list comprehension consists of brackets containing an expression followed by a <code>for</code> clause, then zero or more <code>for</code> or <code>if</code> clauses.</p>
<h2>With a condition</h2>
<pre id="cond">evens = [x for x in range(20) if x % 2 == 0]</pre>
<p>The result will be a new list resulting from evaluating the expression in the context of the <code>for</code> and <code>if</code> clauses which follow it.</p>
<h2>Nested</h2>
<pre id="nest">pairs = [(x, y) for x in [1, 2, 3] for y in [3, 1, 4] if x != y]</pre>
<p>Comprehensions can contain complex expressions and nested functions.</p>
"""


SLOW = """import numpy as np

nums = range(1_000_000)

# the usual way
squares = []
for n in nums:
    squares.append(n * n)

"""

SCENARIOS = {
    "showcase": {
        "kind": "face+screen",
        "voice": "am_michael",
        "instructions": """A punchy coding tip: why Python loops are slow and what to use instead. Professional, not cheap.
Show the code as I write it and the benchmark numbers. Make the 100x pop, chart the three timings.
Plug learnwithzero.com at the end and show the site. Blur the background behind me.
Lower third when I start: Pranav J, "builds things with Python".""",
        "scene": {"mode": "ide", "file": "bench.py", "files": ["bench.py", "README.md"], "project": "speed",
                  "code": SLOW, "term": True, "cursor0": [1250, 640]},
        "beats": [
            {"say": "Okay, is it recording? Yeah. Okay.", "pause": 1.4},
            {"say": "Your Python loop is probably a hundred times slower than it needs to be.", "pause": 0.5},
            {"say": "Here's the usual way. A for loop that, uh, that appends one square at a time.", "pause": 0.4,
             "do": [{"type": "move", "to": [560, ly(7)], "at": 0.6, "d": 0.8}, {"type": "select", "from": 6, "to": 8, "at": 1.6}]},
            {"say": "Wait, no. Let me redo that.", "pause": 0.8, "do": [{"type": "deselect", "at": 0.2}]},
            {"say": "Here's the usual way. A for loop that appends one square at a time.", "pause": 0.4,
             "do": [{"type": "move", "to": [560, ly(7)], "at": 0.4, "d": 0.7}, {"type": "select", "from": 6, "to": 8, "at": 1.4}]},
            {"say": "Swap it for a list comprehension, and it's already about twice as fast.", "pause": 0.4,
             "do": [{"type": "deselect", "at": 0.0}, {"type": "caret", "line": 10, "at": 0.2},
                    {"type": "type", "line": 10, "text": "squares = [n * n for n in nums]", "at": 0.5, "d": 2.4}]},
            {"say": "But if your data is numbers, use numpy.", "pause": 0.4,
             "do": [{"type": "type", "line": 10, "text": "\nsquares = np.arange(1_000_000) ** 2", "at": 0.3, "d": 2.0}]},
            {"say": "Let's time all three on a million numbers.", "pause": 1.2,
             "do": [{"type": "move", "to": [700, 920], "at": 0.3, "d": 0.6}, {"type": "click", "at": 0.9},
                    {"type": "term", "text": "$ python bench.py", "at": 1.0, "d": 0.9}]},
            {"say": "The loop took ninety milliseconds. The comprehension, fifty. And numpy? One.", "pause": 0.6,
             "do": [{"type": "out", "text": "loop            92 ms\ncomprehension   51 ms\nnumpy            1 ms", "at": 0.2}]},
            {"say": "Because the loop pays for everything, every single time. The lookups, the method calls, the type checks, the temporary objects, all of it, a million times.", "pause": 0.4, "speed": 1.25},
            {"say": "Numpy does the whole thing in one go, in C.", "pause": 0.6},
            {"say": "If you want to actually learn this stuff by building real projects, check out learn with zero dot com.", "pause": 0.3},
            {"say": "They train you for the hottest roles, and you build projects in a simulated world.", "pause": 0.4},
            {"say": "Use numpy. Your laptop will thank you.", "pause": 1.0},
            {"say": "Okay, I'm stopping.", "pause": 1.0},
        ],
    },
    "react-usestate": {
        "kind": "face+screen",
        "voice": "am_michael",
        "instructions": """Explaining React's useState to beginners. Fast and punchy, under 40 seconds.
Highlight useState and setCount. Cut my mistakes and the setup / stop-recording bits.
Add a simple diagram of the update cycle: setCount -> re-render -> new value.""",
        "scene": {"mode": "ide", "file": "Counter.jsx", "files": ["App.jsx", "Counter.jsx", "index.css", "main.jsx"],
                  "project": "react-demo", "code": REACT_CODE, "cursor0": [1300, 700]},
        "beats": [
            {"say": "Okay, is this recording? Yeah, okay. Okay.", "pause": 1.6},
            {"say": "Most beginners get React state completely wrong.", "pause": 0.4},
            {"say": "Here's, um, here's the one hook you actually need.", "pause": 0.5,
             "do": [{"type": "move", "to": [380, ly(4)], "at": 0.3, "d": 0.7}, {"type": "click", "at": 1.0}, {"type": "caret", "line": 4, "at": 1.0}]},
            {"say": "It's called use state.", "pause": 0.3,
             "do": [{"type": "type", "line": 4, "text": "  const [count, setCount] = useState(0);", "at": 0.1, "d": 2.2},
                    {"type": "move", "to": [900, ly(7)], "at": 0.2, "d": 0.6}]},
            {"say": "You give it a starting value, and it hands you back two things.", "pause": 0.3,
             "do": [{"type": "move", "to": [700, ly(4)], "at": 0.6, "d": 0.6}, {"type": "select", "from": 4, "to": 4, "at": 1.5}]},
            {"say": "The current value, and a function to update it.", "pause": 0.5},
            {"say": "So the, uh, wait. Let me say that again.", "pause": 0.9, "do": [{"type": "deselect", "at": 0.5}]},
            {"say": "Every time you call set count, React re-renders the component with the new value.", "pause": 0.4,
             "do": [{"type": "caret", "line": 4, "at": 0.2},
                    {"type": "type", "line": 4, "text": "\n  return <button onClick={() => setCount(count + 1)}>{count}</button>;", "at": 0.4, "d": 3.4}]},
            {"say": "Never change count directly, like count plus plus. React won't notice.", "pause": 0.5},
            {"say": "That's it. That's use state.", "pause": 0.4},
            {"say": "Follow for more React tips.", "pause": 1.0},
            {"say": "Okay, let me stop the recording.", "pause": 1.0},
        ],
    },
    "git-basics": {
        "kind": "combined",
        "voice": "am_adam",
        "instructions": """Git in 30 seconds for first-year students. Clear and calm.
Cut the tangent about my co-op. Add a diagram: working directory -> staging area -> commit.
Zoom into the terminal when I type commands.""",
        "scene": {"mode": "ide", "file": "notes.md", "files": ["notes.md", "main.py"], "project": "first-repo",
                  "code": "# My first repo\n\nSome notes.\n", "term": True, "cursor0": [1000, 600]},
        "beats": [
            {"say": "Alright, let's, uh, let's go.", "pause": 1.2},
            {"say": "Git saves your work in three steps, and once you get them, it clicks.", "pause": 0.5},
            {"say": "First, git init turns this folder into a repository.", "pause": 0.4,
             "do": [{"type": "move", "to": [700, 900], "at": 0.2, "d": 0.6}, {"type": "click", "at": 0.8},
                    {"type": "term", "text": "$ git init", "at": 1.0, "d": 1.0},
                    {"type": "out", "text": "Initialized empty Git repository in C:/dev/first-repo/.git/", "at": -0.3}]},
            {"say": "By the way, I actually learned git during my first co-op, which was a whole story, but, anyway.", "pause": 0.8},
            {"say": "Then git add puts your changes in the staging area.", "pause": 0.4,
             "do": [{"type": "term", "text": "$ git add .", "at": 0.6, "d": 0.8}]},
            {"say": "That's like, um, choosing what goes into the next snapshot.", "pause": 0.5},
            {"say": "And git commit saves that snapshot for good, with a message.", "pause": 0.4,
             "do": [{"type": "term", "text": "$ git commit -m \"first commit\"", "at": 0.5, "d": 1.6},
                    {"type": "out", "text": "[main (root-commit) 3f2a1b9] first commit\n 2 files changed, 14 insertions(+)", "at": -0.4}]},
            {"say": "Init once. Add and commit every time you make progress.", "pause": 0.6},
            {"say": "Okay, that's it, stopping.", "pause": 1.0},
        ],
    },
    "listcomp-docs": {
        "kind": "screen",
        "voice": "bf_emma",
        "instructions": """Voiceover only, I'm not on camera. Python list comprehensions for beginners.
Zoom into the code examples as I talk about them. Keep it tight.""",
        "scene": {"mode": "browser", "url": "docs.python.org/3/tutorial/datastructures.html#list-comprehensions",
                  "page": DOCS, "cursor0": [1500, 500]},
        "beats": [
            {"say": "Hmm. Okay.", "pause": 1.4},
            {"say": "If you write Python loops just to build a list, stop.", "pause": 0.5},
            {"say": "This is the long way. Make an empty list, loop, and append every item.", "pause": 0.4,
             "do": [{"type": "move", "to": [560, 430], "at": 0.3, "d": 0.8}, {"type": "mark", "id": "loop", "at": 0.9}]},
            {"say": "A list comprehension does the same thing in one line.", "pause": 0.4,
             "do": [{"type": "unmark", "id": "loop", "at": 0.0}, {"type": "scroll", "by": 330, "at": 0.2, "d": 0.9},
                    {"type": "move", "to": [600, 470], "at": 1.0, "d": 0.6}, {"type": "mark", "id": "comp", "at": 1.6}]},
            {"say": "The expression first, then the for clause, all inside square brackets.", "pause": 0.6},
            {"say": "And you can, um, you can filter too. Add an if at the end, and you only keep the even numbers.", "pause": 0.4,
             "do": [{"type": "unmark", "id": "comp", "at": 0.0}, {"type": "scroll", "by": 290, "at": 0.3, "d": 0.9},
                    {"type": "mark", "id": "cond", "at": 2.4}]},
            {"say": "One line instead of three, and it's actually faster.", "pause": 0.6},
            {"say": "Okay, I think that's good.", "pause": 1.0},
        ],
    },
    "python-bug": {
        "kind": "face+screen",
        "voice": "am_eric",
        "instructions": """How to find a bug from a Python traceback. Keep it under 30 seconds.
Start with the payoff: read the LAST line of the traceback first. Cut the long pauses.""",
        "scene": {"mode": "ide", "file": "scores.py", "files": ["scores.py", "scores.csv"], "project": "grades",
                  "code": PY_BUG, "term": True, "cursor0": [1200, 500], "fs": 18},
        "beats": [
            {"say": "So I have this script, and it crashes.", "pause": 0.5,
             "do": [{"type": "move", "to": [700, 920], "at": 0.5, "d": 0.6}, {"type": "click", "at": 1.1},
                    {"type": "term", "text": "$ python scores.py", "at": 1.2, "d": 0.9}]},
            {"say": "Here's the error.", "pause": 2.6,
             "do": [{"type": "out", "text": "Traceback (most recent call last):\n  File \"scores.py\", line 15, in <module>\n    print(average(load_scores(\"scores.csv\")))\n  File \"scores.py\", line 6, in load_scores\n    scores[name] = int(score)\nValueError: invalid literal for int() with base 10: ' 91\\n'", "at": 0.2}]},
            {"say": "Most people read this from the top. Don't.", "pause": 0.4},
            {"say": "Read the last line first. It says, invalid literal for int.", "pause": 0.4,
             "do": [{"type": "move", "to": [760, 1052], "at": 0.6, "d": 0.7}]},
            {"say": "Then the line right above it tells you where. Line six.", "pause": 2.4,
             "do": [{"type": "move", "to": [560, ly(6)], "at": 1.2, "d": 0.8}, {"type": "select", "from": 6, "to": 6, "at": 2.0}]},
            {"say": "The score has a space and a newline in it, so int can't parse it.", "pause": 0.4},
            {"say": "Strip it, and it works.", "pause": 0.4,
             "do": [{"type": "deselect", "at": 0.0}, {"type": "file", "name": "scores.py", "at": 0.2,
                     "code": PY_BUG.replace("int(score)", "int(score.strip())")}, {"type": "select", "from": 6, "to": 6, "at": 0.4}]},
            {"say": "Last line first. Every time.", "pause": 1.2},
        ],
    },
    "study-tips": {
        "kind": "face",
        "voice": "am_michael",
        "instructions": """Three study tips for CS students. Add a numbered list graphic for the three tips as I say them.
Keep my face for the intro and the outro. Energetic.""",
        "beats": [
            {"say": "Um, okay.", "pause": 1.0},
            {"say": "Three things I wish I knew before my first CS exam.", "pause": 0.5},
            {"say": "One. Do the practice problems before you reread the notes.", "pause": 0.4},
            {"say": "Rereading feels productive, but it, uh, it isn't.", "pause": 0.6},
            {"say": "Two. Explain your code out loud, like to a rubber duck.", "pause": 0.4},
            {"say": "If you can't explain it, you don't understand it yet.", "pause": 0.6},
            {"say": "Three. Sleep. Seriously. Your brain stores what you learned while you sleep.", "pause": 0.5},
            {"say": "Save this for exam season.", "pause": 1.2},
        ],
    },
    "retakes": {
        "kind": "face",
        "voice": "am_adam",
        "instructions": """Why recursion needs a base case. For first-years, calm and clear.
I messed up a few times, keep only my clean takes.""",
        "beats": [
            {"say": "Can you hear me? Okay, cool. Three, two, one.", "pause": 1.5},
            {"say": "Every recursive function needs two things, a base case and a", "pause": 0.9},
            {"say": "Every recursive function needs two things. A base case, and a recursive step.", "pause": 0.5},
            {"say": "The base case is where it stops.", "pause": 0.4},
            {"say": "Without it, the function calls itself forever, and you get a stack overflow.", "pause": 0.5},
            {"say": "Python gives up after about a thousand calls.", "pause": 0.4},
            {"say": "So, um, the recursive step has to, has to make the problem smaller. Hmm, no, let me redo that.", "pause": 1.0},
            {"say": "The recursive step has to make the problem smaller, so you actually reach the base case.", "pause": 0.5},
            {"say": "Base case first. Then shrink the problem.", "pause": 0.5},
            {"say": "Alright, cut. That's a wrap.", "pause": 1.0},
        ],
    },
    "site-plug": {
        "kind": "face",
        "voice": "bf_emma",
        "instructions": """A quick plug for a free study tool, learnwithzero.com. Friendly, punchy, under 25 seconds.
Show the website when I mention it.""",
        "beats": [
            {"say": "Okay, okay. Is it on? Yep.", "pause": 1.3},
            {"say": "I found the fastest way to actually learn to code.", "pause": 0.4},
            {"say": "It's called learn with zero dot com.", "pause": 0.5},
            {"say": "You pick a project, and it teaches you exactly what you need, nothing more.", "pause": 0.4},
            {"say": "Oh, and funny story, my roommate thought it was a dating app at first, anyway.", "pause": 0.7},
            {"say": "It's free. Go try it.", "pause": 1.0},
            {"say": "Okay, I'm stopping.", "pause": 1.0},
        ],
    },
}
