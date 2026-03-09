import asyncio
from browser_use import Agent, Browser, ChatOpenAI

from dotenv import load_dotenv
load_dotenv()  # Load environment variables from .env file
import os 
api_key = os.getenv("OPENROUTER_API_KEY")
if not api_key:
    raise ValueError("OPENROUTER_API_KEY not found in environment variables. Please set it in your .env file.")

browser = Browser(
    headless=False,   # force visible browser
)

llm = ChatOpenAI(
    model="openai/gpt-4o-mini",   # example OpenRouter model name
    base_url="https://openrouter.ai/api/v1",
    api_key=api_key,
)

agent = Agent(
    task="Open example.com and tell me the page title",
    browser=browser,
    llm=llm,
)


asyncio.run(agent.run())