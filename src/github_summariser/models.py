from pydantic import BaseModel, HttpUrl


class SummaryRequest(BaseModel):
    repo_url: HttpUrl


class RepoSummaryResponse(BaseModel):
    repository: str
    summary: str
    what_it_does: str
    technologies: list[str]
    structure: list[str]

