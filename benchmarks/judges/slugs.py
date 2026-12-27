"""Checks for the task "URL slugs". They use only what the request says."""

import random
import re

import pytest
from slugs import slugify


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Café au lait!", "cafe-au-lait"),
        ("Hello, World", "hello-world"),
        ("  Many   spaces  ", "many-spaces"),
        ("Ten Tips - for 2026", "ten-tips-for-2026"),
        ("Crème Brûlée à la Señora", "creme-brulee-a-la-senora"),
        ("already-a-slug", "already-a-slug"),
        ("7", "7"),
    ],
)
def test_examples(title: str, slug: str) -> None:
    assert slugify(title) == slug


@pytest.mark.parametrize("title", ["!!!", "", "   ", "---"])
def test_nothing_left_is_an_error(title: str) -> None:
    with pytest.raises(ValueError):
        slugify(title)


def test_every_slug_fits_in_a_url() -> None:
    rng = random.Random(1)
    alphabet = "abcXYZ019 -_.,!?/éüñÇ\t\n&%'\""
    for _ in range(2000):
        title = "a" + "".join(rng.choices(alphabet, k=rng.randint(0, 30)))
        slug = slugify(title)
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug), (title, slug)
        assert slugify(slug) == slug
