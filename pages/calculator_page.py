"""Page object for the GlobalSQA AngularJS calculator."""

import re

from selenium.common.exceptions import NoSuchElementException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select


class CalculatorPage:
    URL = "https://www.globalsqa.com/angularJs-protractor/SimpleCalculator/"

    _NUMBER_FIELDS = (By.CSS_SELECTOR, "input")
    _OPERATION = (By.TAG_NAME, "select")
    _PAGE_TEXT = (By.TAG_NAME, "body")
    _SYMBOLS = {
        "+": ("+", "add", "addition"),
        "-": ("-", "subtract", "subtraction"),
        "*": ("*", "multiply", "multiplication"),
        "/": ("/", "divide", "division"),
        "**": ("**", "^", "pow", "power", "exponent", "exponential"),
    }

    def __init__(self, driver):
        self.driver = driver

    def open(self):
        self.driver.get(self.URL)
        return self

    def _enter_number(self, index, value):
        fields = self.driver.find_elements(*self._NUMBER_FIELDS)
        if len(fields) < 2:
            raise NoSuchElementException("Expected two calculator number fields")
        field = fields[index]
        field.clear()
        field.send_keys(str(value))

    def enter_first_number(self, number):
        self._enter_number(0, number)

    def enter_second_number(self, number):
        self._enter_number(1, number)

    def select_operation(self, operation):
        operation = str(operation).strip()
        candidates = self._SYMBOLS.get(operation, (operation,))
        selector = Select(self.driver.find_element(*self._OPERATION))
        options = {option.text.strip().lower(): option for option in selector.options}
        for candidate in candidates:
            option = options.get(candidate.lower())
            if option is not None:
                selector.select_by_visible_text(option.text)
                return
        raise ValueError(
            f"Operation {operation!r} is not available. "
            f"Available operations: {', '.join(options)}"
        )

    def get_result(self):
        """Return the displayed result from the calculator expression."""
        text = self.driver.find_element(*self._PAGE_TEXT).text
        # The calculator renders an expression ending in ``= result``.
        matches = re.findall(r"=\s*([^\r\n]+)", text)
        if not matches:
            raise AssertionError(f"Calculator result is not displayed; page text: {text!r}")
        return matches[-1].strip()
