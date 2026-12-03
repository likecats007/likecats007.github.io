---
title: "EIP-1155(ERC-1155): 여러 토큰 유형을 한 컨트랙트에서 관리하기"
description: "ERC-1155의 tokenId 구조와 배치 전송, 수신 훅, ENS Name Wrapper 사례 및 승인 권한의 보안상 의미를 정리한다."
pubDate: 2026-12-03T13:08
category: 블로그/기술문서
tags: [Ethereum, EIP-1155, ERC-1155, 토큰표준, 스마트컨트랙트]
draft: false
---

## 들어가며

게임에는 골드처럼 수량으로 쌓이는 자산, 반복해서 발행되는 아이템, 하나씩 구별되는 희귀 장비가 함께 존재할 수 있다. 이를 전부 별도 토큰 컨트랙트로 나누면 배포와 연동이 복잡해진다. EIP-1155는 한 컨트랙트가 여러 종류의 토큰 ID를 관리하고, 여러 ID를 한 번에 전송할 수 있도록 만든 멀티 토큰 표준이다.

## 기존 토큰 구조의 불편함

ERC-20은 기본적으로 한 컨트랙트가 하나의 대체 가능한 토큰 단위를 관리한다. ERC-721은 컬렉션 컨트랙트 안에서 고유한 NFT들을 표현한다. 프로젝트가 수천 종류의 게임 아이템을 만들 때 각각 컨트랙트를 배포하고, 각 컨트랙트와 반복해서 상호작용하는 구조는 비효율적일 수 있다.

EIP-1155는 하나의 컨트랙트에서 여러 `tokenId`를 다루도록 한다. ID마다 공급량과 메타데이터를 구분할 수 있고, 구현 방식에 따라 대체 가능한 자산, NFT, 또는 그 중간 형태를 표현할 수 있다. 여러 ID를 묶어 이동하는 기능도 포함한다. [EIP-1155 공식 명세](https://eips.ethereum.org/EIPS/eip-1155)

## 핵심 동작

- `balanceOf(account, id)`: 주소가 특정 ID를 몇 개 보유하는지 조회한다.
- `balanceOfBatch(accounts, ids)`: 여러 주소와 ID의 잔액을 함께 조회한다.
- `safeTransferFrom`: 하나의 ID와 수량을 전송한다.
- `safeBatchTransferFrom`: 여러 ID와 각각의 수량을 한 번에 전송한다.
- `setApprovalForAll`: 운영자가 보유자의 여러 ID를 관리하도록 승인한다.
- `TransferSingle`, `TransferBatch`, `URI` 이벤트: 잔액 변화와 메타데이터 정보를 추적하게 한다.

ERC-1155는 상태 조회 인터페이스뿐 아니라 컨트랙트 수신자의 동작도 규정한다. 받는 주소가 컨트랙트라면 `onERC1155Received` 또는 `onERC1155BatchReceived` 훅을 호출해 수신을 확인한다. 표준은 이 콜백 전에 잔액 변경과 이벤트가 반영되어야 한다고 정한다. 수신 컨트랙트는 어떤 ID와 수량이 들어왔는지 확인하고 필요한 로직을 실행할 수 있다.

배치 전송은 여러 트랜잭션을 한 번의 호출로 묶을 수 있어, 여러 종류의 토큰을 반복 전송하는 경우 호출과 가스 비용을 줄이는 데 도움이 된다. 다만 실제 비용은 ID 수와 구현·저장 상태에 달려 있으므로 모든 상황에서 단일 전송보다 저렴하다고 단정할 수는 없다. [EIP-1155 배치 전송 설계](https://eips.ethereum.org/EIPS/eip-1155#batch-transfers)

## 실제 사용 사례: ENS Name Wrapper

ENS Name Wrapper는 이더리움 메인넷에 배포된 컨트랙트다. 일반 `.eth` 이름은 원래 ERC-721 토큰으로 소유권을 표현한다. 이름을 래핑하면 기존 ERC-721 소유권을 Name Wrapper 컨트랙트로 넘기고, 사용자에게 해당 이름을 나타내는 ERC-1155 토큰을 발급한다. 이름 소유권과 만료·하위 이름 권한 같은 기능을 묶어 다루는 실제 사례다. [ENS Name Wrapper 컨트랙트 문서](https://docs.ens.domains/wrapper/contracts/), [ENS 배포 주소](https://docs.ens.domains/learn/deployments/)

## 보안상 주의할 점

`setApprovalForAll`은 컨트랙트 하나 안의 여러 토큰 ID를 운영자에게 관리하도록 허용한다. 아이템을 한 번에 거래하기에는 편리하지만, 악성 또는 취약한 운영자에게 넓은 권한을 주면 여러 자산이 위험해질 수 있다. 승인 주소와 회수 가능 여부를 확인해야 한다.

수신 훅은 상대 컨트랙트 코드를 호출한다. 토큰 구현자는 콜백을 부르기 전 상태 변경 순서를 지키고 재진입 가능성을 고려해야 한다. 표준이 정하는 수신 확인 규칙이 계약 코드 전체의 보안을 대신 보장해 주는 것은 아니다.

## 정리

ERC-1155는 여러 자산 유형을 한 컨트랙트와 공통 인터페이스로 묶고, 배치 전송으로 반복 작업을 줄이려 한다. 특히 아이템이 많은 게임이나 여러 토큰을 묶어 다루는 서비스에서 유용하다. 한 컨트랙트에서 다양한 자산을 관리하는 편의와 함께, 광범위한 운영자 승인과 수신 콜백이 만드는 위험도 함께 평가해야 한다.

## 참고 자료

- [EIP-1155: Multi Token Standard](https://eips.ethereum.org/EIPS/eip-1155)
- [ENS Name Wrapper Contract Details](https://docs.ens.domains/wrapper/contracts/)
- [ENS contract deployments](https://docs.ens.domains/learn/deployments/)
