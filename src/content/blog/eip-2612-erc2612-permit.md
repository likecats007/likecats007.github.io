---
title: "EIP-2612(ERC-2612): 서명으로 처리하는 ERC-20 토큰 승인"
description: "permit이 approve의 두 트랜잭션 흐름을 어떻게 줄이는지, EIP-712 서명과 Uniswap V2 사용 사례, 피싱·재사용 위험을 정리한다."
pubDate: 2026-12-03T13:08
category: 블로그/기술문서
tags: [Ethereum, EIP-2612, ERC-2612, EIP-712, 스마트컨트랙트]
draft: false
---

## 들어가며

ERC-20 토큰을 디앱에 처음 사용할 때 `approve` 트랜잭션을 보내고, 이어서 스왑이나 예치 트랜잭션을 보내는 경우가 많다. 두 작업 각각에 온체인 트랜잭션과 가스가 필요하다. EIP-2612는 토큰 소유자가 서명으로 사용 승인을 만들 수 있도록 `permit` 기능을 확장해 이 흐름을 개선한다.

## 왜 permit이 필요했나

기본 ERC-20의 `approve`는 호출한 주소(`msg.sender`)가 자신의 allowance를 변경한다. 사용자가 디앱과 상호작용하려면 승인 트랜잭션을 먼저 보내야 하고, 그 다음 실제 기능 실행 트랜잭션을 보내야 할 수 있다. 토큰 승인만 할 때에도 사용자는 가스용 ETH를 보유해야 한다.

EIP-2612는 EIP-20에 `permit`을 추가한다. 이 함수는 `msg.sender`를 이용한 직접 승인 대신, 사용자가 만든 서명으로 `allowance[owner][spender]`를 변경한다. 서명 데이터는 EIP-712의 typed structured data 형식을 따른다. [EIP-2612 명세](https://eips.ethereum.org/EIPS/eip-2612), [EIP-712 명세](https://eips.ethereum.org/EIPS/eip-712)

## permit이 동작하는 방식

서명에는 보통 다음 항목이 묶인다.

- `owner`: 토큰 소유자
- `spender`: 토큰을 사용할 주소
- `value`: 허용할 수량
- `nonce`: 해당 소유자의 순차 사용 번호
- `deadline`: 서명이 유효한 마지막 시각

누군가 `permit` 함수를 호출하면 컨트랙트가 서명을 검증하고 allowance를 설정한 뒤 nonce를 증가시킨다. nonce는 같은 서명이 다시 쓰이는 것을 막는다. EIP-712 도메인 구분자는 서명을 해당 컨트랙트와 체인에 묶어 다른 도메인에서의 재사용 위험을 줄이도록 설계된다.

서명만으로 블록체인 상태가 바뀌는 것은 아니다. 누군가 그 서명을 포함한 트랜잭션을 제출해야 하며, 트랜잭션에는 여전히 가스가 든다. 다만 디앱이나 릴레이어가 `permit`과 실제 작업을 한 트랜잭션으로 묶으면 사용자는 승인 전용 트랜잭션을 따로 보내지 않을 수 있다. 사용자가 가스를 직접 내지 않는 경우에는 릴레이어 등 다른 주체가 비용을 부담한다.

## 실제 사용 사례: Uniswap V2 LP 토큰

Uniswap V2 Pair 컨트랙트의 LP 토큰에는 `permit` 구현이 있고, Router02에는 `removeLiquidityWithPermit` 함수가 있다. 이 함수는 서명을 통해 라우터에 LP 토큰 allowance를 설정한 뒤, 같은 호출 흐름에서 유동성을 제거한다. 따라서 사용자는 별도의 LP 토큰 승인 트랜잭션 없이 인출을 진행할 수 있다. Uniswap V2는 이더리움 메인넷에 배포되어 있으며, 공식 배포 문서와 소스 코드에서 해당 경로를 확인할 수 있다. [Uniswap V2 메인넷 배포 주소](https://developers.uniswap.org/docs/protocols/v2/deployments), [UniswapV2Pair permit 소스](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol), [Router02 removeLiquidityWithPermit 소스](https://github.com/Uniswap/v2-periphery/blob/master/contracts/UniswapV2Router02.sol)

## 적용 범위와 보안 주의점

모든 ERC-20 토큰이 ERC-2612의 `permit`을 지원하는 것은 아니다. 지갑이나 디앱은 컨트랙트가 지원하는 인터페이스를 확인하고, 지원하지 않는 경우 기존 `approve` 흐름으로 전환할 수 있어야 한다. 이름이 “permit”인 다른 구현은 `value`, `deadline` 등 세부 규칙이 다를 수 있으므로, 함수 이름만 같다고 EIP-2612와 호환된다고 가정하면 안 된다.

서명 요청은 승인 트랜잭션이 아니더라도 실제 토큰 사용 권한을 만들 수 있다. 서명 전에 도메인, 승인 대상, 허용량, 만료 시각을 확인해야 한다. 유효기간이 짧으면 오래된 서명이 뒤늦게 제출될 가능성을 줄일 수 있다. EIP-2612는 기존 ERC-20 승인 변경 경쟁 조건도 그대로 적용된다고 명시한다. [EIP-2612 보안 고려사항](https://eips.ethereum.org/EIPS/eip-2612#security-considerations)

## 정리

ERC-2612는 ERC-20의 승인 구조를 바꾸지 않고, 서명 기반 `permit`을 추가해 사용 흐름을 줄인다. 이는 디앱이 서명과 작업을 묶는 데 유용하지만, 가스를 없애는 기능은 아니며 토큰별 지원 여부도 다르다. permit 서명을 받을 때에는 이를 단순 로그인이나 일반 메시지 서명으로 오해하지 말고, 승인 권한을 만드는 서명인지 확인해야 한다.

## 참고 자료

- [EIP-2612: Permit Extension for EIP-20 Signed Approvals](https://eips.ethereum.org/EIPS/eip-2612)
- [EIP-712: Typed structured data hashing and signing](https://eips.ethereum.org/EIPS/eip-712)
- [Uniswap V2 deployments](https://developers.uniswap.org/docs/protocols/v2/deployments)
- [Uniswap V2 Pair source code](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol)
- [Uniswap V2 Router02 source code](https://github.com/Uniswap/v2-periphery/blob/master/contracts/UniswapV2Router02.sol)
