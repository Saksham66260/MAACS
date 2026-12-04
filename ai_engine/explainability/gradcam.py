import torch
import torch.nn.functional as F


class GradCAMPlusPlus:
    def __init__(self, model, target_layer):
        self.model = model
        self.target_layer = target_layer
        self.activations = None
        self.gradients = None

    def _forward_hook(self, module, inputs, output):
        self.activations = output
        output.register_hook(self._save_gradient)

    def _save_gradient(self, grad):
        self.gradients = grad

    def __call__(self, tensor, class_index=None):
        handle = self.target_layer.register_forward_hook(self._forward_hook)
        was_training = self.model.training
        self.model.eval()
        try:
            with torch.enable_grad():
                tensor = tensor.clone().requires_grad_(True)
                logits = self.model(tensor)
                if class_index is None:
                    class_index = int(logits.argmax(dim=1))
                self.model.zero_grad(set_to_none=True)
                score = logits[0, class_index]
                score.backward()
                activations = self.activations.detach()[0]
                gradients = self.gradients.detach()[0]
        finally:
            handle.remove()
            self.model.train(was_training)
        grads_sq = gradients.pow(2)
        grads_cube = gradients.pow(3)
        sum_activations = activations.sum(dim=(1, 2), keepdim=True)
        denominator = 2 * grads_sq + sum_activations * grads_cube
        denominator = torch.where(denominator != 0, denominator, torch.ones_like(denominator))
        alphas = grads_sq / denominator
        weights = (alphas * F.relu(gradients)).sum(dim=(1, 2))
        cam = F.relu((weights[:, None, None] * activations).sum(dim=0))
        cam = cam - cam.min()
        peak = cam.max()
        if peak > 0:
            cam = cam / peak
        height, width = tensor.shape[-2:]
        cam = F.interpolate(cam[None, None], size=(height, width), mode="bilinear", align_corners=False)[0, 0]
        return cam.cpu().numpy(), class_index
