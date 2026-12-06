"""Run with a user-supplied compatible compiled model: python -m app.coral_probe /models/model_edgetpu.tflite"""
import sys

def main():
    import numpy as np
    from tflite_runtime.interpreter import Interpreter, load_delegate
    delegate = load_delegate('libedgetpu.so.1')
    interpreter = Interpreter(model_path=sys.argv[1], experimental_delegates=[delegate])
    interpreter.allocate_tensors()
    for tensor in interpreter.get_input_details():
        interpreter.set_tensor(tensor['index'], np.zeros(tensor['shape'], dtype=tensor['dtype']))
    interpreter.invoke()
    print('Compiled model invocation succeeded; zero-input smoke test only.')

if __name__ == '__main__':
    main()
