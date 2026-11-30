import unittest

import todo_app


class TodoAppContractTests(unittest.TestCase):
    def test_add_task_returns_title_and_incomplete_status(self):
        task = todo_app.add_task("Read the graph state")
        self.assertEqual(task["title"], "Read the graph state")
        self.assertFalse(task["completed"])

    def test_list_tasks_returns_added_tasks(self):
        todo_app.add_task("Run tests")
        self.assertTrue(any(item["title"] == "Run tests" for item in todo_app.list_tasks()))


if __name__ == "__main__":
    unittest.main()
