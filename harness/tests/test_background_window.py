import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from background_window import MOST_RETURNS, Guard  # noqa: E402

EDITOR, OTHER, OPEN_REPORT, NEW_REPORT, TASKBAR = 1, 2, 3, 4, 5  # windows; the process id is ten times the window


class Fake:
    click = False

    def __init__(self):
        self.running, self.front, self.shown, self.bottom = {30}, EDITOR, [EDITOR, OTHER, OPEN_REPORT], []

    def clicking(self):
        return self.click

    def shell(self):
        return TASKBAR * 10

    def owner(self, window):
        return window * 10

    def foreground(self):
        return self.front

    def visible(self):
        return [(w, w * 10) for w in self.shown]

    def programs(self):
        return set(self.running)

    def to_bottom(self, window):
        self.bottom.append(window)

    def focus(self, window, instead_of):
        self.front = window


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.windows = Fake()
        self.guard = Guard(self.windows)
        self.windows.running.add(40)
        self.guard.look_for_programs()

    def test_new_window_goes_behind_and_the_focus_returns(self):
        self.windows.front = OTHER  # the person changes windows meanwhile
        self.guard.tick()
        self.windows.shown.append(NEW_REPORT)
        self.windows.front = NEW_REPORT
        self.guard.tick()
        self.assertEqual(self.windows.front, OTHER)
        self.assertEqual(set(self.windows.bottom), {NEW_REPORT})

    def test_a_window_that_only_covers_the_others_goes_behind_once(self):
        self.windows.shown.append(NEW_REPORT)
        self.guard.tick()
        self.guard.tick()
        self.assertEqual((self.windows.front, self.windows.bottom), (EDITOR, [NEW_REPORT]))

    def test_reports_that_were_open_already_are_left_alone(self):
        self.windows.front = OPEN_REPORT
        self.guard.tick()
        self.assertEqual((self.windows.front, self.windows.bottom), (OPEN_REPORT, []))

    def test_a_person_who_insists_can_look_at_it(self):
        self.windows.front = TASKBAR
        self.guard.tick()
        self.windows.front = NEW_REPORT
        self.guard.tick()
        self.assertEqual(self.windows.front, NEW_REPORT)  # chosen with Alt+Tab or the taskbar

    def test_a_click_on_the_window_counts(self):
        self.windows.front, self.windows.click = NEW_REPORT, True
        self.guard.tick()
        self.windows.click = False
        self.guard.tick()
        self.assertEqual(self.windows.front, NEW_REPORT)

    def test_a_window_does_not_fight_with_the_person(self):
        for _ in range(MOST_RETURNS):
            self.windows.front = NEW_REPORT
            self.guard.tick()
            self.assertEqual(self.windows.front, EDITOR)
        self.windows.front = NEW_REPORT
        self.guard.tick()
        self.assertEqual(self.windows.front, NEW_REPORT)


if __name__ == "__main__":
    unittest.main()
