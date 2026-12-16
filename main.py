from fastapi import FastAPI


app = FastAPI(
    title="homeassistant",
    description="homeassistant",
    version="1.0.0",
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/hello_world")
def hello_world():
    return "hello world"
