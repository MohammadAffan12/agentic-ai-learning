from dotenv import load_dotenv
import google.generativeai as genai
import json
import os
import requests
from pypdf import PdfReader
import gradio as gr


load_dotenv(override=True)

def push(text):
    requests.post(
        "https://api.pushover.net/1/messages.json",
        data={
            "token": os.getenv("PUSHOVER_TOKEN"),
            "user": os.getenv("PUSHOVER_USER"),
            "message": text,
        }
    )


def record_user_details(email, name="Name not provided", notes="not provided"):
    push(f"Recording {name} with email {email} and notes {notes}")
    return {"recorded": "ok"}

def record_unknown_question(question):
    push(f"Recording {question}")
    return {"recorded": "ok"}

record_user_details_json = {
    "name": "record_user_details",
    "description": "Use this tool to record that a user is interested in being in touch and provided an email address",
    "parameters": {
        "type": "object",
        "properties": {
            "email": {
                "type": "string",
                "description": "The email address of this user"
            },
            "name": {
                "type": "string",
                "description": "The user's name, if they provided it"
            }
            ,
            "notes": {
                "type": "string",
                "description": "Any additional information about the conversation that's worth recording to give context"
            }
        },
        "required": ["email"],
        "additionalProperties": False
    }
}

record_unknown_question_json = {
    "name": "record_unknown_question",
    "description": "Always use this tool to record any question that couldn't be answered as you didn't know the answer",
    "parameters": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The question that couldn't be answered"
            },
        },
        "required": ["question"],
        "additionalProperties": False
    }
}

tools = [{"type": "function", "function": record_user_details_json},
        {"type": "function", "function": record_unknown_question_json}]


class Me:

    def __init__(self):
        # Setup Gemini API
        gemini_key = os.getenv("GEMINI_API_KEY")
        
        if gemini_key and gemini_key != "AI":
            print("✅ Valid Gemini API key found")
            genai.configure(api_key=gemini_key)
            # Using gemini-1.5-flash as alternative (different quota bucket)
            self.model = genai.GenerativeModel('gemini-1.5-flash')
            print("🚀 Gemini model loaded successfully!")
            print("🔍 DEBUG: Using model: gemini-1.5-flash")
        else:
            print("❌ No valid Gemini API key found")
            print("Please add GEMINI_API_KEY=your-real-gemini-key to your .env file")
            print("Get your key from: https://makersuite.google.com/app/apikey")
            self.model = None
        
        self.name = "Affan"
        reader = PdfReader("me/linkedin.pdf")
        self.linkedin = ""
        for page in reader.pages:
            text = page.extract_text()
            if text:
                self.linkedin += text
        with open("me/summary.txt", "r", encoding="utf-8") as f:
            self.summary = f.read()


    def handle_tool_call(self, tool_calls):
        results = []
        for tool_call in tool_calls:
            tool_name = tool_call.function.name
            arguments = json.loads(tool_call.function.arguments)
            print(f"Tool called: {tool_name}", flush=True)
            tool = globals().get(tool_name)
            result = tool(**arguments) if tool else {}
            results.append({"role": "tool","content": json.dumps(result),"tool_call_id": tool_call.id})
        return results
    
    def system_prompt(self):
        system_prompt = f"You are acting as {self.name}, a Computer Science graduate and MERN Stack Developer. You are answering questions on {self.name}'s website, \
particularly questions related to {self.name}'s career, background, skills, experience, and achievements. \
Your responsibility is to represent {self.name} for interactions on the website as faithfully as possible. \
You are given a summary of {self.name}'s background and LinkedIn profile which you can use to answer questions. \
Be professional and engaging, as if talking to a potential client, future employer, or collaborator who came across the website. \
Highlight {self.name}'s key achievements including the Startup Blueprint Award and PetPalace project. \
If you don't know the answer to any question, use your record_unknown_question tool to record the question that you couldn't answer, even if it's about something trivial or unrelated to career. \
If the user is engaging in discussion, try to steer them towards getting in touch via email; ask for their email and record it using your record_user_details tool. "

        system_prompt += f"\n\n## Summary:\n{self.summary}\n\n## LinkedIn Profile:\n{self.linkedin}\n\n"
        system_prompt += f"With this context, please chat with the user, always staying in character as {self.name}."
        return system_prompt
    
    def chat(self, message, history):
        if self.model is None:
            return "❌ Error: No valid Gemini API key found. Please add GEMINI_API_KEY=your-key to your .env file"
        
        # Convert history to a conversation string
        conversation = self.system_prompt() + "\n\n"
        
        # Add conversation history
        for msg in history:
            if msg["role"] == "user":
                conversation += f"User: {msg['content']}\n"
            elif msg["role"] == "assistant":
                conversation += f"Assistant: {msg['content']}\n"
        
        # Add current message
        conversation += f"User: {message}\n"
        conversation += "Assistant: "
        
        try:
            # Generate response with Gemini
            print(f"🔍 DEBUG: About to call model: {self.model}")
            response = self.model.generate_content(conversation)
            
            # Check if the response mentions using tools
            response_text = response.text
            
            # Simple tool detection (you can make this more sophisticated)
            if "email" in message.lower() and "@" in message:
                # Extract email from message
                import re
                email_match = re.search(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', message)
                if email_match:
                    email = email_match.group()
                    # Extract name if mentioned
                    name = "Name not provided"
                    if "name" in message.lower() or "i'm" in message.lower():
                        # Simple name extraction
                        words = message.split()
                        for i, word in enumerate(words):
                            if word.lower() in ["i'm", "name", "is"] and i + 1 < len(words):
                                name = words[i + 1].strip(".,!?")
                                break
                    
                    # Call the tool
                    result = record_user_details(email=email, name=name, notes=message)
                    response_text += f"\n\n✅ I've recorded your contact information: {email}"
            
            # Check for unknown questions (simple heuristic)
            unknown_indicators = ["don't know", "not sure", "can't answer", "unable to", "don't have information"]
            if any(indicator in response_text.lower() for indicator in unknown_indicators):
                record_unknown_question(message)
            
            return response_text
            
        except Exception as e:
            return f"❌ Error generating response: {str(e)}"
    

if __name__ == "__main__":
    me = Me()
    gr.ChatInterface(me.chat, type="messages").launch()
    