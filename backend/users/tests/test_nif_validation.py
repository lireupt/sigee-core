from django.test import SimpleTestCase
from unittest.mock import patch
import requests

from users.utils.nif_validation import is_valid_portuguese_nif, validar_nif_empresa


class NifValidationTests(SimpleTestCase):
    def test_checksum_validation_accepts_valid_portuguese_nif(self):
        self.assertTrue(is_valid_portuguese_nif("501964843"))

    def test_checksum_validation_rejects_invalid_portuguese_nif(self):
        self.assertFalse(is_valid_portuguese_nif("501964842"))

    @patch("users.utils.nif_validation.requests.get")
    def test_valid_response_returns_data(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.return_value = {
            "valid": True,
            "type": "company",
            "name": "Empresa Teste",
            "status": "active",
        }

        data = validar_nif_empresa("501964843")
        self.assertEqual(
            data,
            {"nome": "Empresa Teste", "atividade": None, "ativo": True},
        )

    @patch("users.utils.nif_validation.requests.get")
    def test_invalid_response_returns_none(self, mock_get):
        mock_get.return_value.status_code = 404
        data = validar_nif_empresa("509999990")
        self.assertIsNone(data)

    @patch("users.utils.nif_validation.requests.get")
    def test_request_exception_returns_none(self, mock_get):
        mock_get.side_effect = requests.RequestException
        data = validar_nif_empresa("509999990")
        self.assertIsNone(data)
