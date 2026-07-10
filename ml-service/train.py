import os
import sys

def main():
    print("Starting ML Forgery model compilation and export...")
    
    # Try to import torch and dependencies
    try:
        import torch
        import torch.nn as nn
        import torch.optim as optim
        import numpy as np
    except ImportError:
        print("PyTorch is not installed. To run the full training script, install torch and torchvision.")
        print("We will generate a simple mock/skeleton ONNX model file using a lightweight fallback if possible, or exit.")
        generate_stub_onnx_without_torch()
        sys.exit(0)

    # Simple ResNet-style Backbone block
    class SimpleCNN(nn.Module):
        def __init__(self):
            super(SimpleCNN, self).__init__()
            # Input: 3 x 224 x 224
            self.features = nn.Sequential(
                nn.Conv2d(3, 16, kernel_size=3, padding=1),
                nn.BatchNorm2d(16),
                nn.ReLU(),
                nn.MaxPool2d(2, 2), # 16 x 112 x 112
                
                nn.Conv2d(16, 32, kernel_size=3, padding=1),
                nn.BatchNorm2d(32),
                nn.ReLU(),
                nn.MaxPool2d(2, 2), # 32 x 56 x 56
                
                nn.Conv2d(32, 64, kernel_size=3, padding=1),
                nn.BatchNorm2d(64),
                nn.ReLU(),
                nn.AdaptiveAvgPool2d((1, 1)) # 64 x 1 x 1
            )
            self.classifier = nn.Sequential(
                nn.Linear(64, 32),
                nn.ReLU(),
                nn.Dropout(0.2),
                nn.Linear(32, 2) # 2 classes: 0 = genuine, 1 = forged
            )

        def forward(self, x):
            x = self.features(x)
            x = torch.flatten(x, 1)
            x = self.classifier(x)
            return x

    # 1. Generate synthetic dataset
    # Genuine: clean gradients
    # Forged: gradients with random dark blocks/lines (tampering)
    print("Generating synthetic dataset (clean vs tampered document images)...")
    num_samples = 100
    X = []
    y = []
    for i in range(num_samples):
        # Base gradient image
        img = np.zeros((3, 224, 224), dtype=np.float32)
        for c in range(3):
            val = np.random.rand() * 0.5
            img[c, :, :] = np.linspace(val, val + 0.3, 224)
            
        is_forged = i % 2 == 1
        if is_forged:
            # Draw random "forgery" blocks or high-contrast noise
            x_start = np.random.randint(20, 180)
            y_start = np.random.randint(20, 180)
            img[:, x_start:x_start+25, y_start:y_start+25] = np.random.rand(3, 25, 25)
            y.append(1)
        else:
            y.append(0)
            
        X.append(img)

    X_tensor = torch.tensor(np.array(X), dtype=torch.float32)
    y_tensor = torch.tensor(y, dtype=torch.long)

    # 2. Train model
    print("Training CNN model for 5 epochs...")
    model = SimpleCNN()
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=0.001)

    model.train()
    for epoch in range(5):
        optimizer.zero_grad()
        outputs = model(X_tensor)
        loss = criterion(outputs, y_tensor)
        loss.backward()
        optimizer.step()
        print(f"Epoch {epoch+1}/5 - Loss: {loss.item():.4f}")

    # 3. Export to ONNX
    model.eval()
    dummy_input = torch.randn(1, 3, 224, 224)
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forgery_model.onnx")
    
    print(f"Exporting model to ONNX format at: {output_path}")
    torch.onnx.export(
        model,
        dummy_input,
        output_path,
        export_params=True,
        opset_version=11,
        do_constant_folding=True,
        input_names=['input'],
        output_names=['output'],
        dynamic_axes={'input': {0: 'batch_size'}, 'output': {0: 'batch_size'}}
    )
    print("Model exported successfully!")

def generate_stub_onnx_without_torch():
    """
    If PyTorch is not available, try generating a mock ONNX structure using the 'onnx' library,
    or write a stub flag file.
    """
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forgery_model.onnx")
    try:
        import onnx
        from onnx import helper, TensorProto
        print("Using Python 'onnx' package to construct a stub model...")
        
        # Create a simple graph that takes input [batch, 3, 224, 224] 
        # and returns logits [batch, 2] by average pooling and a linear projection.
        node_def = helper.make_node(
            'ReduceMean',
            inputs=['input'],
            outputs=['mean_out'],
            axes=[2, 3],
            keepdims=0
        )
        
        # Dense weight: shape [2, 3]
        weight_init = helper.make_tensor(
            name='weight',
            data_type=TensorProto.FLOAT,
            dims=[2, 3],
            vals=[0.1, -0.2, 0.3, -0.4, 0.5, -0.6]
        )
        
        node_matmul = helper.make_node(
            'MatMul',
            inputs=['mean_out', 'weight'],
            outputs=['output']
        )
        
        graph_def = helper.make_graph(
            [node_def, node_matmul],
            'stub_forgery_model',
            [helper.make_tensor_value_info('input', TensorProto.FLOAT, ['N', 3, 224, 224])],
            [helper.make_tensor_value_info('output', TensorProto.FLOAT, ['N', 2])],
            initializer=[weight_init]
        )
        
        model_def = helper.make_model(graph_def, producer_name='certverify-stub-generator')
        onnx.save(model_def, output_path)
        print(f"Successfully generated stub ONNX model at: {output_path}")
    except Exception as e:
        print(f"Could not generate stub ONNX model programmatically: {e}.")
        # Create a placeholder empty file
        with open(output_path, "w") as f:
            f.write("placeholder")
        print(f"Created placeholder file at {output_path}")

if __name__ == "__main__":
    main()
