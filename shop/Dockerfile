FROM node:24-alpine@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5 AS graphics
ADD --checksum=sha256:6a831e501974e52888e996ef7f02dd6e4d964e469717f3171249a14049d8b8d9 https://registry.npmjs.org/three/-/three-0.188.0.tgz /three.tgz
RUN tar xzf /three.tgz package/LICENSE package/build/three.module.js package/build/three.core.js \
    package/examples/jsm/controls/OrbitControls.js package/examples/jsm/loaders/GLTFLoader.js \
    package/examples/jsm/utils/BufferGeometryUtils.js package/examples/jsm/utils/SkeletonUtils.js

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
RUN useradd --create-home shop && mkdir /state && chown shop /state
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SHOP_LISTEN=0.0.0.0
WORKDIR /factory
COPY shop/requirements.txt ./shop/
RUN pip install --no-cache-dir -r shop/requirements.txt
COPY --from=graphics /package /three
COPY LICENSE ./
COPY tests/workshop.py tests/hall.oip ./tests/
COPY shop ./shop
RUN chmod -R a+rX /factory /three
USER shop
CMD ["python", "-m", "shop", "--journal", "/state/shop.db"]
