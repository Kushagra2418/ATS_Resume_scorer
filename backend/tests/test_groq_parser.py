import json
import unittest
from unittest.mock import Mock, patch

from backend.services import groq_parser


class ParseResumeTests(unittest.TestCase):
    def test_groq_output_limit_stays_below_free_tier_cap(self):
        client = Mock()
        client.chat.completions.create.return_value.choices = [
            Mock(message=Mock(content="{}"))
        ]

        result = groq_parser._call_groq(
            client, "system", "prompt", groq_parser.RESUME_RESPONSE_FORMAT
        )

        self.assertEqual(result, "{}")
        self.assertLessEqual(groq_parser.GROQ_MAX_OUTPUT_TOKENS, 900)
        self.assertEqual(
            client.chat.completions.create.call_args.kwargs["max_tokens"],
            groq_parser.GROQ_MAX_OUTPUT_TOKENS,
        )
        self.assertTrue(
            client.chat.completions.create.call_args.kwargs["response_format"]["json_schema"]["strict"]
        )

    def test_valid_json_is_returned_without_retry(self):
        response = json.dumps({"skills": ["Python"]})

        with patch.object(groq_parser, "_get_client", return_value=object()), patch.object(
            groq_parser, "_call_groq", return_value=response
        ) as call_groq:
            result = groq_parser.parse_resume("Python developer")

        self.assertEqual(result["skills"], ["Python"])
        call_groq.assert_called_once()
        self.assertTrue(
            call_groq.call_args.args[3]["json_schema"]["strict"]
        )

    def test_json_surrounded_by_explanation_is_parsed(self):
        response = 'Here is the result:\n{"skills": ["Python"]}\nDone.'

        self.assertEqual(groq_parser._try_parse_json(response), {"skills": ["Python"]})

    def test_invalid_json_is_retried(self):
        response = json.dumps({"skills": ["Python"]})

        with patch.object(groq_parser, "_get_client", return_value=object()), patch.object(
            groq_parser, "_call_groq", side_effect=["not json", response]
        ) as call_groq:
            result = groq_parser.parse_resume("Python developer")

        self.assertEqual(result["skills"], ["Python"])
        self.assertEqual(call_groq.call_count, 2)
        self.assertIn("Keep the output short", call_groq.call_args.args[2])

    def test_failed_parse_does_not_include_model_output_in_error(self):
        private_text = "private-resume-detail"

        with patch.object(groq_parser, "_get_client", return_value=object()), patch.object(
            groq_parser, "_call_groq", side_effect=[private_text, private_text]
        ):
            with self.assertRaises(ValueError) as error:
                groq_parser.parse_resume("resume content")

        self.assertNotIn(private_text, str(error.exception))


if __name__ == "__main__":
    unittest.main()
