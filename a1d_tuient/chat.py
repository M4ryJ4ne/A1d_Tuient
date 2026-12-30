from uuid import uuid4

from .core import APIError, CoreError
from .history import History, items


def new_request(message):
    return {"request_id": str(uuid4()), "message": message}


class Chat:
    def __init__(self, client, output, outbox):
        self.client = client
        self.output = output
        self.outbox = outbox
        self.views = False
        self.snapshot = None

    def start(self):
        state = self.client.initial_state or self.client.state()
        self.output("project", state.get("active_project"))
        self.history = History(self.client, self.output, state)
        if self.views:
            self.history.cursor = state["cursor"]
        else:
            self.history.start()
        return self.sync()

    def sync(self):
        previous = self.history.cursor, self.history.revision
        resolved = self.reconcile()
        if previous == (self.history.cursor, self.history.revision):
            self.history.sync()
        self.refresh()
        return resolved

    def page(self, event, **params):
        if self.views and self.history.project:
            params["view"] = self.history.project
        records = items(self.client.call("history", limit=100, **params))
        if records and (("before" in params and records[-1]["cursor"] >= params["before"])
                        or ("after" in params and records[0]["cursor"] <= params["after"])):
            raise CoreError("Overlapping history pages.")
        if event:
            self.output(event, records)
        return records

    def refresh(self):
        key = self.history.revision, self.history.cursor, self.history.project, self.history.resets
        if not self.views or key == self.snapshot:
            return
        info = self.client.call("projects")
        if (not isinstance(info.get("projects"), list)
                or not all(isinstance(row, dict) and isinstance(row.get("slug"), str)
                           and isinstance(row.get("name"), str) for row in info["projects"])
                or not isinstance(info.get("modules", []), list)):
            raise CoreError("Invalid project catalog.")
        self.output("snapshot", (self.history.project, info, self.page(None)))
        self.snapshot = key

    def edit_project(self, body):
        self.client.call("projects", body)
        self.snapshot = None
        return self.sync()

    def card(self, slug):
        card = self.client.call("projects", project=slug).get("card")
        if not card or not isinstance(card, dict) or not all(isinstance(v, list) for v in card.values()):
            raise CoreError("Invalid project card.")
        self.output("card", (slug, card))

    def older(self):
        self.history.older()

    def send(self, message, *, latest=False):
        if not self.reconcile():
            return False
        if latest:
            self.page("latest")
        data = new_request(message)
        if not self.outbox.put(data):
            self.output("notice", "Another session has a pending message.")
            return
        try:
            return self.submit(data)
        except APIError as error:
            if error.status == 422:
                self.outbox.remove(data)
            raise

    def submit(self, data):
        if "chat.sse" not in self.client.features:
            self.finish(data, self.client.call("chat", data))
            return
        try:
            result = self.client.stream(data, self.receive)
        except APIError as error:
            if error.status in {404, 405}:
                result = self.client.call("chat", data)
            elif error.status in {401, 403, 422}:
                raise
            else:
                return self.recover_stream(data, error)
        except CoreError as error:
            return self.recover_stream(data, error)
        finally:
            self.output("stream_end", None)
        self.finish(data, result)

    def recover_stream(self, data, error):
        result = self.status(data)
        if result is None:
            raise error
        return self.apply_status(data, result)

    def receive(self, event, data):
        field = "text" if event == "delta" else "stage"
        value = data.get(field)
        if isinstance(value, str):
            self.output(event, value)

    def status(self, data):
        try:
            return self.client.call("requests/" + data["request_id"])
        except APIError as error:
            if error.status != 404:
                raise
            return None

    def reconcile(self):
        data = self.outbox.get()
        if data is None:
            return True
        result = self.status(data)
        if result is None:
            return self.submit(data) is not False
        return self.apply_status(data, result)

    def apply_status(self, data, result):
        status = result.get("status")
        if status == "pending":
            return False
        if status == "failed":
            self.outbox.remove(data)
            self.output("complete", None)
            self.output("notice", "Previous request failed. You can send a new message.")
            task = result.get("task")
            if isinstance(task, dict) and isinstance(task.get("id"), str):
                self.output("notice", "Resume task: /resume " + task["id"])
        elif status == "complete":
            self.finish(data, result)
        else:
            raise CoreError("Core вернул неизвестный статус отправки.")
        return True

    def finish(self, data, result):
        if not isinstance(result.get("response"), str) or type(result.get("cursor")) is not int:
            raise CoreError("Ответ Core не содержит текста или курсора.")
        self.history.sync()
        if self.history.cursor < result["cursor"]:
            raise CoreError("Итог пока отсутствует в журнале Core. Повторите /sync.")
        self.refresh()
        self.outbox.remove(data)
        self.output("complete", None)
