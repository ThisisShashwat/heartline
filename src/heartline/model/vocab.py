"""Category and entity type strings (architecture.md section 2).

From wakatime-cli v2.28.4, `pkg/heartbeat/category.go` and `entity.go`. These are names for the
values wakatime-cli sends, not a whitelist: heartbeat columns keep whatever string a source
carried, so a category that is not listed here is stored as is.
"""

from enum import StrEnum


class Category(StrEnum):
    CODING = "coding"
    ADVISING = "advising"
    AI_CODING = "ai coding"
    BROWSING = "browsing"
    BUILDING = "building"
    CODE_REVIEWING = "code reviewing"
    COMMUNICATING = "communicating"
    DEBUGGING = "debugging"
    DESIGNING = "designing"
    INDEXING = "indexing"
    LEARNING = "learning"
    MANUAL_TESTING = "manual testing"
    MEETING = "meeting"
    NOTES = "notes"
    PLANNING = "planning"
    RESEARCHING = "researching"
    RUNNING_TESTS = "running tests"
    SUPPORTING = "supporting"
    TRANSLATING = "translating"
    WRITING_DOCS = "writing docs"
    WRITING_TESTS = "writing tests"


class EntityType(StrEnum):
    FILE = "file"
    DOMAIN = "domain"
    URL = "url"
    EVENT = "event"
    APP = "app"
