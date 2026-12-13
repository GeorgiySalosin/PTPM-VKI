"""UI scenarios covering the GlobalSQA calculator's operations."""

import unittest

from selenium import webdriver

from pages.calculator_page import CalculatorPage


class CalculatorTests(unittest.TestCase):
    def setUp(self):
        self.driver = webdriver.Chrome()
        self.driver.implicitly_wait(5)
        self.calculator = CalculatorPage(self.driver).open()

    def tearDown(self):
        self.driver.quit()

    def calculate(self, first, operation, second):
        self.calculator.enter_first_number(first)
        self.calculator.enter_second_number(second)
        self.calculator.select_operation(operation)
        return self.calculator.get_result()

    def assert_result(self, actual, expected):
        self.assertAlmostEqual(float(actual), expected, places=7)

    def test_addition(self):
        self.assert_result(self.calculate(7, "+", 5), 12)

    def test_subtraction(self):
        self.assert_result(self.calculate(7, "-", 5), 2)

    def test_multiplication(self):
        self.assert_result(self.calculate(7, "*", 5), 35)

    def test_division(self):
        self.assert_result(self.calculate(7, "/", 2), 3.5)

    def test_exponentiation_is_not_supported_by_the_site(self):
        with self.assertRaisesRegex(ValueError, "not available"):
            self.calculator.select_operation("**")

    def test_negative_and_decimal_boundary_values(self):
        self.assert_result(self.calculate(-2.5, "+", 0.5), -2)

    def test_zero_as_operand(self):
        self.assert_result(self.calculate(0, "*", 15), 0)

    def test_division_by_zero_displays_null(self):
        result = self.calculate(5, "/", 0).strip().casefold()
        self.assertEqual(result, "null")


if __name__ == "__main__":
    unittest.main()
