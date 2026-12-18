const stage = document.querySelector("#stage");
const canvas = document.querySelector("#surface");
const fallback = document.querySelector("#fallback");
const motion = matchMedia("(prefers-reduced-motion: reduce)");

const vertex = `
@vertex
fn vs_main(@builtin(vertex_index) i: u32) -> VertexOutput {
  let p = vec2f(f32((i << 1u) & 2u), f32(i & 2u));
  return VertexOutput(vec4f(p * vec2f(2.0, -2.0) + vec2f(-1.0, 1.0), 0.0, 1.0), p);
}
struct VertexOutput {
  @builtin(position) position: vec4f,
  @location(0) uv: vec2f,
}
`;

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

async function load(url, signal) {
  const response = await fetch(new URL(url, import.meta.url), { signal });
  if (!response.ok) throw new Error(`Card asset failed to load (${response.status}).`);
  return response;
}

async function initGpu(signal, onLost) {
  if (!navigator.gpu) return null;
  let device, context, texture, uniform, bitmap;
  const dispose = () => {
    context?.unconfigure();
    uniform?.destroy();
    texture?.destroy();
    bitmap?.close();
    bitmap = null;
    device?.destroy();
  };

  try {
    const adapter = await navigator.gpu.requestAdapter();
    if (!adapter) return null;
    signal.throwIfAborted();
    device = await adapter.requestDevice();
    signal.throwIfAborted();
    const [code, lettering] = await Promise.all([
      load("./foil.wgsl", signal).then(response => response.text()),
      load("./lettering.png", signal).then(response => response.blob()),
    ]);
    bitmap = await createImageBitmap(lettering, { colorSpaceConversion: "none" });
    signal.throwIfAborted();

    context = canvas.getContext("webgpu");
    if (!context) {
      dispose();
      return null;
    }
    const format = navigator.gpu.getPreferredCanvasFormat();
    const fragment = device.createShaderModule({ code });
    const compilation = await fragment.getCompilationInfo();
    const errors = compilation.messages.filter(message => message.type === "error");
    if (errors.length) throw new Error(errors.map(message => message.message).join("\n"));
    const pipeline = await device.createRenderPipelineAsync({
      layout: "auto",
      vertex: { module: device.createShaderModule({ code: vertex }), entryPoint: "vs_main" },
      fragment: { module: fragment, entryPoint: "fs_main", targets: [{ format }] },
      primitive: { topology: "triangle-list" },
    });
    signal.throwIfAborted();

    const textureSize = [bitmap.width, bitmap.height];
    texture = device.createTexture({
      size: textureSize,
      format: "rgba8unorm",
      usage: GPUTextureUsage.TEXTURE_BINDING | GPUTextureUsage.COPY_DST | GPUTextureUsage.RENDER_ATTACHMENT,
    });
    device.queue.copyExternalImageToTexture({ source: bitmap }, { texture }, textureSize);
    bitmap.close();
    bitmap = null;
    const params = new Float32Array(8);
    uniform = device.createBuffer({
      size: params.byteLength,
      usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST,
    });
    const bindings = device.createBindGroup({
      layout: pipeline.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: uniform } },
        { binding: 1, resource: texture.createView() },
        { binding: 2, resource: device.createSampler({ magFilter: "linear", minFilter: "linear" }) },
      ],
    });
    context.configure({ device, format, alphaMode: "premultiplied" });
    device.lost.then(info => {
      if (!signal.aborted && info.reason !== "destroyed") onLost();
    });

    return {
      render(tiltX, tiltY, lightX, lightY, hover) {
        const density = clamp(devicePixelRatio || 1, 1, 2);
        const width = clamp(Math.round(stage.clientWidth * density), 1, device.limits.maxTextureDimension2D);
        const height = clamp(Math.round(stage.clientHeight * density), 1, device.limits.maxTextureDimension2D);
        if (canvas.width !== width) canvas.width = width;
        if (canvas.height !== height) canvas.height = height;
        params.set([width, height, tiltX, tiltY, lightX, lightY, hover]);
        device.queue.writeBuffer(uniform, 0, params);
        const encoder = device.createCommandEncoder();
        const pass = encoder.beginRenderPass({
          colorAttachments: [{
            view: context.getCurrentTexture().createView(),
            clearValue: { r: 0, g: 0, b: 0, a: 0 },
            loadOp: "clear",
            storeOp: "store",
          }],
        });
        pass.setPipeline(pipeline);
        pass.setBindGroup(0, bindings);
        pass.draw(3);
        pass.end();
        device.queue.submit([encoder.finish()]);
      },
      dispose,
    };
  } catch (error) {
    dispose();
    if (!signal.aborted) console.warn("Using the HTML card fallback.", error);
    return null;
  }
}

function mount() {
  const abort = new AbortController();
  const { signal } = abort;
  let frame = null, last = 0, gpu;
  let pointerX = 0, pointerY = 0, targetHover = 0;
  let tiltX = 0, tiltY = 0, hover = 0, lightX = .2, lightY = -.25;

  const schedule = () => {
    if (frame === null && !signal.aborted) frame = requestAnimationFrame(render);
  };

  const useFallback = () => {
    gpu?.dispose();
    gpu = null;
    delete stage.dataset.renderer;
    schedule();
  };

  function render(now) {
    frame = null;
    const delta = last ? Math.min((now - last) / 1000, .1) : 1 / 60;
    last = now;
    const weight = motion.matches ? 1 : 1 - Math.exp(-10 * delta);
    const targetX = motion.matches ? 0 : clamp(pointerX, -1, 1) * .16 * targetHover;
    const targetY = motion.matches ? 0 : -clamp(pointerY, -1, 1) * .12 * targetHover;
    tiltX += (targetX - tiltX) * weight;
    tiltY += (targetY - tiltY) * weight;
    hover += (targetHover - hover) * weight;
    if (targetHover > 0) {
      lightX += (pointerX - lightX) * weight;
      lightY += (pointerY - lightY) * weight;
    }
    if (gpu) {
      try {
        gpu.render(tiltX, tiltY, lightX, lightY, hover);
      } catch (error) {
        console.warn("Using the HTML card fallback.", error);
        useFallback();
      }
    }
    if (!gpu) {
      fallback.style.setProperty("--ry", `${tiltX * 100}deg`);
      fallback.style.setProperty("--rx", `${tiltY * 100}deg`);
      fallback.style.setProperty("--lx", `${clamp((lightX + 1) * 50, 0, 100)}%`);
      fallback.style.setProperty("--ly", `${clamp((lightY + 1) * 50, 0, 100)}%`);
      fallback.style.setProperty("--light", hover);
    }
    const lightDistance = targetHover > 0 ? Math.abs(pointerX - lightX) + Math.abs(pointerY - lightY) : 0;
    if (Math.abs(targetX - tiltX) + Math.abs(targetY - tiltY) + Math.abs(targetHover - hover) + lightDistance > .002) {
      schedule();
    } else {
      last = 0;
    }
  }

  function move(event) {
    if (!event.isPrimary) return;
    const rect = stage.getBoundingClientRect();
    const scale = Math.max(1, Math.min(rect.height, rect.width * 1.35));
    pointerX = (event.clientX - rect.left - rect.width / 2) * 2.5 / (.64 * scale);
    pointerY = (event.clientY - rect.top - rect.height / 2) * 2.5 / (.91 * scale);
    const dx = Math.max(0, Math.abs(pointerX) - 1) * .64;
    const dy = Math.max(0, Math.abs(pointerY) - 1) * .91;
    const proximity = Math.max(0, 1 - Math.hypot(dx, dy) / 1.28);
    targetHover = proximity * proximity * (3 - 2 * proximity);
    schedule();
  }

  function leave() {
    targetHover = 0;
    schedule();
  }

  stage.addEventListener("pointermove", move, { signal, passive: true });
  stage.addEventListener("pointerdown", event => {
    if (event.isPrimary && event.pointerType !== "mouse") stage.setPointerCapture(event.pointerId);
    move(event);
  }, { signal, passive: true });
  stage.addEventListener("pointerleave", leave, { signal });
  stage.addEventListener("pointercancel", leave, { signal });
  stage.addEventListener("pointerup", event => {
    if (event.pointerType !== "mouse") leave();
  }, { signal });
  stage.addEventListener("blur", leave, { signal });
  stage.addEventListener("keydown", event => {
    const direction = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (event.key === "Escape") leave();
    if (!direction) return;
    event.preventDefault();
    pointerX = clamp(pointerX + direction[0] * .25, -1, 1);
    pointerY = clamp(pointerY + direction[1] * .25, -1, 1);
    targetHover = 1;
    schedule();
  }, { signal });

  const resize = new ResizeObserver(schedule);
  resize.observe(stage);
  motion.addEventListener("change", schedule, { signal });
  schedule();
  void initGpu(signal, useFallback).then(renderer => {
    if (!renderer) return;
    if (signal.aborted) {
      renderer.dispose();
      return;
    }
    gpu = renderer;
    stage.dataset.renderer = "webgpu";
    schedule();
  });

  return () => {
    abort.abort();
    if (frame !== null) cancelAnimationFrame(frame);
    resize.disconnect();
    gpu?.dispose();
    delete stage.dataset.renderer;
  };
}

let cleanup = mount();
window.addEventListener("pagehide", () => {
  cleanup?.();
  cleanup = null;
});
window.addEventListener("pageshow", () => {
  cleanup ??= mount();
});
