from pydantic import BaseModel, HttpUrl


class SummaryRequest(BaseModel):
    github_url: HttpUrl


class RepoSummaryResponse(BaseModel):
    summary: str
    technologies: list[str]
    structure: str


class ErrorResponse(BaseModel):
    status: str = "error"
    message: str
