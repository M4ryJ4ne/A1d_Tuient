from .core import CoreError


def items(page):
    records = page.get("items")
    if not isinstance(records, list) or type(page.get("cursor")) is not int:
        raise CoreError("Core вернул некорректную страницу истории.")
    previous = 0
    for record in records:
        if (not isinstance(record, dict) or type(record.get("cursor")) is not int
                or record["cursor"] <= previous or not isinstance(record.get("content"), str)
                or not isinstance(record.get("role"), str)):
            raise CoreError("Core вернул некорректную реплику.")
        previous = record["cursor"]
    return records


class History:
    def __init__(self, client, output, state):
        self.client = client
        self.output = output
        self.legacy = state["legacy_history"]
        self.revision = -1
        self.resets = 0
        self.cursor = 0
        self.first = None
        self.more_before = True
        self.project = state.get("active_project")

    def start(self):
        page = self.client.call("history", limit=20)
        self.append(items(page))
        self.cursor = page["cursor"]

    def append(self, records):
        for record in records:
            if self.first is None:
                self.first = record["cursor"]
            self.output("record", record)

    def sync(self):
        while True:
            page = self.client.call("sync", after=self.cursor, revision=self.revision,
                                    legacy_history=str(self.legacy).lower(), timeout=0)
            records = items(page)
            if (type(page.get("revision")) is not int or
                    any(type(page.get(key)) is not bool for key in
                        ("has_more", "reset_history", "legacy_history"))):
                raise CoreError("Core вернул некорректное состояние синхронизации.")
            start = 0 if page["reset_history"] else self.cursor
            if (page["cursor"] != (records[-1]["cursor"] if records else start)
                    or records and records[0]["cursor"] <= start
                    or page["has_more"] and not records):
                raise CoreError("Курсор истории Core не продвигается.")
            if page["reset_history"]:
                self.resets += 1
                self.first = None
                self.more_before = True
                self.output("reset", None)
            project = page.get("active_project")
            if project is not None and not isinstance(project, str):
                raise CoreError("Invalid active project.")
            if project != self.project:
                self.project = project
                self.output("project", project)
            self.append(records)
            self.cursor = page["cursor"]
            self.revision = page["revision"]
            self.legacy = page["legacy_history"]
            if not page["has_more"]:
                return

    def older(self):
        if "history.before" not in self.client.features:
            self.output("notice", "Older pages are unavailable on this server.")
        elif self.first is not None and self.more_before:
            records = items(self.client.call("history", before=self.first, limit=20))
            if records and records[-1]["cursor"] >= self.first:
                raise CoreError("Core вернул пересекающиеся страницы истории.")
            self.more_before = len(records) == 20
            if records:
                self.first = records[0]["cursor"]
                self.output("older", records)
            else:
                self.output("notice", "Start of history.")
        else:
            self.output("notice", "Start of history.")
