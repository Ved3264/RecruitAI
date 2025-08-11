from langchain.chains import LLMChain
from langchain.prompts import PromptTemplate
from langchain.chat_models import ChatOpenAI as OpenAI
import os
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("OPENAI_API_KEY")

formate = "You are a helpful assistant. Please answer the following question: {question}"
template = PromptTemplate(template=formate, input_variables=["question"])

llm = OpenAI(
    model="gpt-4o",api_key=api_key)

chain = LLMChain(llm=llm, prompt=template)

response = chain.invoke({
    "question": "What is the capital of France?"
})

print(response)