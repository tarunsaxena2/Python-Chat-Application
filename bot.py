"""The @bot assistant. Needs: pip install anthropic, and ANTHROPIC_API_KEY set on the server."""
import os

MODEL = "claude-haiku-5-5"


def ask(question):
    """Return a one-line answer. Only this question is sent, not the chat history."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return "I am not set up. The server needs ANTHROPIC_API_KEY."
    try:
        import anthropic

        response = anthropic.Anthropic(timeout=60).messages.create(
            model=MODEL,
            max_tokens=2000,
            system="You are a helper inside a group chat. Answer briefly in plain text, "
                   "in the language of the question.",
            messages=[{"role": "user", "content": question}],
        )
        text = " ".join(block.text for block in response.content if block.type == "text")
    except ImportError:
        return "I am not set up. Run: pip install anthropic"
    except Exception as error:
        print("Bot error:", error)  # details stay in the server log
        return "Sorry, I could not answer right now."
    return " ".join(text.split()) or "Sorry, I have no answer."
