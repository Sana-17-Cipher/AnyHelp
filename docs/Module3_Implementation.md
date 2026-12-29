# Module 3 – Implementation
## Generative AI Module

### 1. Introduction

The Generative AI Module helps AnyHelp users describe coding tasks in plain language and understand the results returned by their laptop. It supports task planning, clarification and error diagnosis.

### 2. Technologies used

The module uses Python, Codex, PyTorch, Hugging Face Transformers and PEFT. Codex produces structured plans. SmolLM2-135M-Instruct, adapted with LoRA, provides local suggestions for selected Python errors.

### 3. Implementation

The laptop agent retrieves relevant project and conversation context before requesting a plan. The plan lists the goal, constraints and steps, and asks the user for clarification when details are missing. After execution, AnyHelp records observed file changes, test output and exit codes. Explicit exception names are reported directly. For supported unlabelled pytest messages, the laptop combines the adapted model with retrieval and displays an estimate when the confidence rules are met.

### 4. Dataset and training

The diagnosis experiment used 329 messages extracted from execution logs in Nebius SWE-agent Trajectories. Preprocessing masked sensitive values, removed duplicate messages and assigned labels from exception headers. The dataset was split by repository into 200 training, 62 validation and 67 test examples. The selected CPU LoRA run used rank 8 for five epochs.

### 5. Results and limitations

The adapted model classified 53 of 67 test messages correctly (79.10%), compared with 47.76% for the pretrained model and 70.15% for a regex baseline. The app's filter showed 45 suggestions, of which 42 matched the recorded labels. Testing verified that the current laptop agent used the saved adapter and persisted its diagnosis. AssertionError recall was 45.45%. Independent human review and physical phone testing remain pending. Codex planning works in the current build, while direct Codex repair is restricted by the execution policy.
