"""Запуск клиента со сценарием ввода: ввод печатается, как в терминале."""
import builtins, sys
import task_client

answers = iter(sys.argv[1:])
def fake_input(prompt=""):
    try:
        value = next(answers)
    except StopIteration:
        raise EOFError
    print(prompt + value)
    return value
builtins.input = fake_input
sys.stderr = sys.stdout
task_client.main()
