"""INT8 spatial echo detector. Weight bank is analytical, not trained on field data."""
from pathlib import Path
import numpy as np, json
import flatbuffers as fb
import tflite as t
from ai_edge_litert.interpreter import Interpreter

def make():
    b=fb.Builder(2048)
    def vec(a):return b.CreateNumpyVector(np.array(a,dtype=np.int32))
    def pack(kind,**kw):
        getattr(t,kind+'Start')(b)
        for k,v in kw.items():getattr(t,kind+'Add'+k)(b,v)
        return getattr(t,kind+'End')(b)
    def seq(items):
        b.StartVector(4,len(items),4)
        for x in reversed(items):b.PrependUOffsetTRelative(x)
        return b.EndVector()
    def tensor(name,shape,idx,scale,dtype=t.TensorType.INT8):
        q=pack('QuantizationParameters',Scale=b.CreateNumpyVector(np.array([scale],np.float32)),ZeroPoint=b.CreateNumpyVector(np.zeros(1,np.int64)))
        return pack('Tensor',Name=b.CreateString(name),Shape=vec(shape),Type=dtype,Buffer=idx,Quantization=q)
    # Spatially matched responses to a local peak, horizontal and vertical ridges and a blob.
    kernels=[[0,-8,0,-8,64,-8,0,-8,0],[-4,-8,-4,16,40,16,-4,-8,-4],
             [-4,16,-4,-8,40,-8,-4,16,-4],[4,8,4,8,16,8,4,8,4]]
    buffers=seq([pack('Buffer'),pack('Buffer',Data=b.CreateByteVector(np.array(kernels,np.int8).tobytes())),
                 pack('Buffer',Data=b.CreateByteVector(np.zeros(4,'<i4').tobytes()))])
    tensors=seq([tensor('echo',[1,24,32,1],0,1/128),tensor('bank',[4,3,3,1],1,1/64),
                 tensor('bias',[4],2,1/8192,t.TensorType.INT32),tensor('responses',[1,24,32,4],0,1/128)])
    opt=pack('Conv2DOptions',StrideH=1,StrideW=1,DilationHFactor=1,DilationWFactor=1,Padding=t.Padding.SAME,FusedActivationFunction=t.ActivationFunctionType.RELU)
    op=pack('Operator',Inputs=vec([0,1,2]),Outputs=vec([3]),BuiltinOptionsType=t.BuiltinOptions.Conv2DOptions,BuiltinOptions=opt)
    graph=pack('SubGraph',Tensors=tensors,Inputs=vec([0]),Outputs=vec([3]),Operators=seq([op]),Name=b.CreateString('AIR8'))
    code=pack('OperatorCode',BuiltinCode=t.BuiltinOperator.CONV_2D,DeprecatedBuiltinCode=t.BuiltinOperator.CONV_2D,Version=3)
    model=pack('Model',Version=3,OperatorCodes=seq([code]),Subgraphs=seq([graph]),Buffers=buffers)
    b.Finish(model,file_identifier=b'TFL3')
    return bytes(b.Output())
def verify(root):
    model=make()
    (root/'echo.tflite').write_bytes(model)
    interp=Interpreter(model_content=model)
    interp.allocate_tensors()
    def run(im):
        interp.set_tensor(0,(im>>1).astype(np.int8).reshape(1,24,32,1))
        interp.invoke()
        return interp.get_tensor(3)[0]
    assert not run(np.zeros((24,32),np.uint8)).any()
    point=np.zeros((24,32),np.uint8);point[10,21]=220
    assert int(run(point).max())==110
    image=np.array(json.loads((root.parent/'fpga/simulation.json').read_text())['luma'],np.uint8)
    y=run(image)
    peak=list(map(int,np.unravel_index(y.argmax(),y.shape)))
    assert peak[:2]==[10,21] and y.max()>=32
    assert run(np.random.default_rng(31).integers(0,40,size=(24,32),dtype=np.uint8)).max()<32
    (root/'model-test.json').write_text(json.dumps(dict(runtime='LiteRT CPU',neutron_executed=False,tests=4,
        target_peak=peak,score=int(y.max()),threshold=32),indent=2))
if __name__=='__main__':verify(Path(__file__).parent)
