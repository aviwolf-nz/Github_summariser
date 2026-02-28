import pytest

from github_summariser.github_client import InvalidGitHubUrl, parse_github_repo_url


def test_parse_valid_repo_url():
    ref = parse_github_repo_url("https://github.com/psf/requests")
    assert ref.owner == "psf"
    assert ref.repo == "requests"
    assert ref.full_name == "psf/requests"


def test_parse_valid_repo_url_with_git_suffix():
    ref = parse_github_repo_url("https://github.com/psf/requests.git")
    assert ref.full_name == "psf/requests"


@pytest.mark.parametrize(
    "url",
    [
        "https://gitlab.com/foo/bar",
        "https://github.com/foo",
        "not-a-url",
    ],
)
def test_parse_invalid_repo_url(url):
    with pytest.raises(InvalidGitHubUrl):
        parse_github_repo_url(url)

