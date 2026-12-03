"""
Author: Joon Sung Park (joonspk@stanford.edu)

File: gpt_structure.py
Description: Prompt wrappers and Gemini memory embedding entry point.
"""
import json
import random
import re
import time 

from gemini_client import GeminiError, GeminiResponseError, gemini_generate
from gemini_embeddings import get_embedding
from utils import debug  # Re-exported for the existing prompt modules.

def temp_sleep(seconds=0.1):
  time.sleep(seconds)

def ChatGPT_single_request(prompt):
  temp_sleep()
  return gemini_generate(prompt)


def GPT4_request(prompt):
  temp_sleep()
  return ChatGPT_request(prompt)


def ChatGPT_request(prompt):
  return gemini_generate(prompt)


def parse_response_json(text):
  """Accept a JSON value, optionally enclosed in one Markdown code fence."""
  text = text.strip()
  fenced = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n?```", text,
                        flags=re.IGNORECASE | re.DOTALL)
  return json.loads(fenced[1] if fenced else text)


def _json_output(text):
  value = parse_response_json(text)
  if not isinstance(value, dict) or "output" not in value or value["output"] is None:
    raise ValueError("Missing or null output")
  return value["output"]


def _validated_response(request, prompt, repeat, fail_safe, validate, cleanup,
                        *, decode=lambda text: text, verbose=False):
  label = getattr(validate, "__qualname__", "prompt").split(".")[0]
  if verbose:
    print(prompt)
  for attempt in range(1, repeat + 1):
    try:
      value = decode(request(prompt))
      if (validate is None or validate(value, prompt=prompt)):
        result = cleanup(value, prompt=prompt) if cleanup is not None else value
        if result is not None:
          return result
      reason = "response failed validation"
    except GeminiResponseError as exc:
      reason = str(exc)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
      reason = f"malformed response ({type(exc).__name__})"
    print(f"Gemini {label} attempt {attempt}/{repeat}: {reason}.")
  print(f"Gemini {label}: validation exhausted after {repeat} attempts; using fallback.")
  return fail_safe


def _json_prompt(prompt, example_output, special_instruction):
  example = json.dumps({"output": example_output}, ensure_ascii=False)
  return (f'"""\n{prompt}\n"""\n'
          f"Output the response to the prompt above in JSON. {special_instruction}\n"
          f"Example output JSON:\n{example}")


def GPT4_safe_generate_response(prompt, example_output, special_instruction,
                                repeat=3, fail_safe_response="error",
                                func_validate=None, func_clean_up=None,
                                verbose=False):
  return _validated_response(
    GPT4_request, _json_prompt(prompt, example_output, special_instruction),
    repeat, fail_safe_response, func_validate, func_clean_up,
    decode=_json_output, verbose=verbose,
  )


def ChatGPT_safe_generate_response(prompt, example_output, special_instruction,
                                   repeat=3, fail_safe_response="error",
                                   func_validate=None, func_clean_up=None,
                                   verbose=False):
  return _validated_response(
    ChatGPT_request, _json_prompt(prompt, example_output, special_instruction),
    repeat, fail_safe_response, func_validate, func_clean_up,
    decode=_json_output, verbose=verbose,
  )


def ChatGPT_safe_generate_response_OLD(prompt, repeat=3, fail_safe_response="error",
                                       func_validate=None, func_clean_up=None,
                                       verbose=False):
  return _validated_response(ChatGPT_request, prompt, repeat, fail_safe_response,
                             func_validate, func_clean_up, verbose=verbose)


def GPT_request(prompt, gpt_parameter):
  """Translate the legacy completion settings used by the prompt templates."""
  temp_sleep()
  return gemini_generate(
    prompt,
    temperature=gpt_parameter["temperature"],
    max_tokens=gpt_parameter["max_tokens"],
    top_p=gpt_parameter["top_p"],
    stop=gpt_parameter["stop"],
  )


def generate_prompt(curr_input, prompt_lib_file): 
  """
  Takes in the current input (e.g. comment that you want to classifiy) and 
  the path to a prompt file. The prompt file contains the raw str prompt that
  will be used, which contains the following substr: !<INPUT>! -- this 
  function replaces this substr with the actual curr_input to produce the 
  final prompt sent to the text generation provider.
  ARGS:
    curr_input: the input we want to feed in (IF THERE ARE MORE THAN ONE
                INPUT, THIS CAN BE A LIST.)
    prompt_lib_file: the path to the promopt file. 
  RETURNS: 
    a str prompt ready for text generation.
  """
  if type(curr_input) == type("string"): 
    curr_input = [curr_input]
  curr_input = [str(i) for i in curr_input]

  with open(prompt_lib_file, encoding="utf-8") as infile:
    prompt = infile.read()
  for count, i in enumerate(curr_input):   
    prompt = prompt.replace(f"!<INPUT {count}>!", i)
  if "<commentblockmarker>###</commentblockmarker>" in prompt: 
    prompt = prompt.split("<commentblockmarker>###</commentblockmarker>")[1]
  return prompt.strip()


def safe_generate_response(prompt, 
                           gpt_parameter,
                           repeat=5,
                           fail_safe_response="error",
                           func_validate=None,
                           func_clean_up=None,
                           verbose=False): 
  return _validated_response(
    lambda text: GPT_request(text, gpt_parameter), prompt, repeat,
    fail_safe_response, func_validate, func_clean_up, verbose=verbose,
  )


if __name__ == '__main__':
  gpt_parameter = {"engine": "text-davinci-003", "max_tokens": 50, 
                   "temperature": 0, "top_p": 1, "stream": False,
                   "frequency_penalty": 0, "presence_penalty": 0, 
                   "stop": ['"']}
  curr_input = ["driving to a friend's house"]
  prompt_lib_file = "prompt_template/test_prompt_July5.txt"
  prompt = generate_prompt(curr_input, prompt_lib_file)

  def __func_validate(gpt_response): 
    if len(gpt_response.strip()) <= 1:
      return False
    if len(gpt_response.strip().split(" ")) > 1: 
      return False
    return True
  def __func_clean_up(gpt_response):
    cleaned_response = gpt_response.strip()
    return cleaned_response

  output = safe_generate_response(prompt, 
                                 gpt_parameter,
                                 5,
                                 "rest",
                                 __func_validate,
                                 __func_clean_up,
                                 True)

  print (output)




















